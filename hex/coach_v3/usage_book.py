"""Local speech ledger. No transcripts, user names, audio, API credentials or remote requests.
Money uses integer billionths of one CNY. Save the applied price with each request.
"""
import hashlib
import re
import sqlite3
import threading
import time
import uuid
from contextlib import closing,contextmanager
from datetime import datetime,timedelta,timezone
from decimal import Decimal,localcontext

ZONE=timezone(timedelta(hours=8))
RATES={"speech-2.8-turbo":200000,"speech-2.8-hd":350000,"cosyvoice-v3.5-flash":80000}
ASR="qwen-audio-3.1-asr-flash"
GROUPS=("game","chat","desk","preview","clone","other")
STORE=None
HAN=re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
DB="""
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,kind TEXT NOT NULL,at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS recent ON runs(at);
CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,run TEXT NOT NULL,at INTEGER NOT NULL,
 model TEXT NOT NULL,qty INTEGER,output INTEGER,cost INTEGER,method TEXT,custom INTEGER,
 first INTEGER,device INTEGER,answer INTEGER);
CREATE INDEX IF NOT EXISTS grouped ON calls(run,at);
CREATE TABLE IF NOT EXISTS snapshots(scope TEXT,category TEXT,day TEXT,stamp TEXT,amount TEXT,delta TEXT,
 PRIMARY KEY(scope,category,day,stamp));
"""
def guid():return uuid.uuid4().hex
def now():return int(time.time()*1000)
def date(ms):return datetime.fromtimestamp(ms/1000,ZONE).strftime("%m-%d %H:%M:%S")
def yuan(n):
    return format(Decimal(n)/1_000_000_000,"f") if n is not None else None
def qty(text):return len(text)+len(HAN.findall(text))
def valid(n,minimum=1):return type(n) is int and minimum<=n<=10_000_000
def start(kind,game=""):
    if kind not in GROUPS:raise ValueError()
    code=guid()
    # An observed numeric game ID can join reconnects. Anonymous game data never guesses.
    if kind=="game" and re.fullmatch("[0-9]{1,26}",str(game)) and int(game)>0:
        code=hashlib.sha256(("game-v1-"+str(game)).encode()).hexdigest()[:32]
    if STORE:STORE.run(code,kind)
    return code
def attempt(run,model,text="",custom=False,answer=None):
    return Ticket(STORE,run,model,text,custom,answer)
def snapshot(data,revision,selection):
    if STORE and revision and data.get("ok"):
        STORE.snapshot(data,revision,selection)
def request(data):
    if STORE:return STORE.read(data)
    return dict(ok=False,message="本机记账未启用。")

class Ticket:
    """One ticket spans all audio packets, including interruptions and device failure."""
    def __init__(self,db,run,model,text,custom,answer):
        self.db=db
        self.id=guid()
        self.run=run
        self.model=model
        self.units=qty(text) if model in RATES else 0
        self.custom=bool(custom and model in ("speech-2.8-hd","speech-2.8-turbo"))
        self.answer=answer if valid(answer,0) else None
        self.first=self.device=self.t=None
        self.lock=threading.Lock()
        self.opened=False
    def sent(self):
        with self.lock:
            if self.opened or not self.db:return
            self.opened=True
            self.t=time.monotonic()
            if self.run in GROUPS:self.run=start(self.run)
            elif not self.run:self.run=start("other")
            self.db.insert(self)
    def mark(self,device=False):
        if self.t is None:return
        ms=max(1,int((time.monotonic()-self.t)*1000))
        with self.lock:
            if device and self.device is None:self.device=ms
            elif not device and self.first is None:self.first=ms
            else:return
    def played(self):
        # Flush after playback. Never block the device callback on disk I/O.
        if self.db and self.opened and self.device is not None:self.db.timing(self)
    def complete(self,obj=None):
        if not self.db or not self.opened:return
        data=obj if type(obj) is dict else {}
        usage=data.get("usage")
        if type(usage) is not dict:usage={}
        if self.model==ASR:
            x,y=usage.get("input_tokens"),usage.get("output_tokens")
            if valid(x) and valid(y,0):self.db.record(self,x,y,x*800+y*2700,"tokens")
        elif self.model in RATES:
            info=data.get("extra_info")
            n=usage.get("characters") if self.model.startswith("cosy") else (
                info.get("usage_characters") if type(info) is dict else None)
            basis="provider" if valid(n) else "text"
            if basis=="text":n=self.units
            if valid(n):self.db.record(self,n,0,n*RATES[self.model],basis)

class Book:
    def __init__(self,path):
        self.path=path
        self.lock=threading.RLock()
        self.fault=False
        self.ready=False
        self.generation=0

    @contextmanager
    def db(self):
        with self.lock,closing(sqlite3.connect(self.path,timeout=.12)) as db,db:
            db.row_factory=sqlite3.Row
            if not self.ready:
                db.executescript(DB)
                self.ready=True
            yield db

    def write(self,sql,args=()):
        try:
            with self.db() as db:db.execute(sql,args)
        except Exception:self.fault=True  # No private exception text in logs or UI.

    def run(self,code,kind):
        self.write("INSERT OR IGNORE INTO runs VALUES(?,?,?)",(code,kind,now()))

    def insert(self,t):
        self.write("""INSERT INTO calls(id,run,at,model,method,custom,answer)
            SELECT ?,id,?,?,?, ?,? FROM runs WHERE id=?""",
            (t.id,now(),t.model,"pending",int(t.custom),t.answer,t.run))

    def record(self,t,x,y,cost,basis):
        self.write("""UPDATE calls SET qty=?,output=?,cost=?,method=?,first=?,device=COALESCE(device,?)
                     WHERE id=? AND method='pending'""",(x,y,cost,basis,t.first,t.device,t.id))

    def timing(self,t):
        self.write("UPDATE calls SET first=?,device=? WHERE id=?",(t.first,t.device,t.id))

    def snapshot(self,data,revision,selection):
        # Never use key material or a plaintext account ID. Different keys or filters never mix.
        if not re.fullmatch("[0-9a-f]{24}",revision):return
        scope=hashlib.sha256((revision+"|"+selection).encode()).hexdigest()[:16]
        wallet=data["kind"]=="balance"
        category="balance" if wallet else ("filtered" if selection else "week")
        try:
            observations=[("",data["as_of"],data["amounts"]["available_amount"])] if wallet else [
                    (r["day"],datetime.now(ZONE).strftime("%Y-%m-%d %H:%M:%S.%f"),r["amounts"]["actual_amount"])
                    for r in data["rows"] if r["amounts"] is not None]
            with self.db() as d,localcontext() as ctx:
                ctx.prec=60
                for day,stamp,amount in observations:
                    last=d.execute("""SELECT stamp,amount FROM snapshots WHERE scope=? AND category=? AND day=?
                      ORDER BY stamp DESC LIMIT 1""",(scope,category,day)).fetchone()
                    if last and (stamp<=last[0] or (not wallet and Decimal(amount)==Decimal(last[1]))):continue
                    delta=format(Decimal(amount)-Decimal(last[1]),"f") if last else None
                    d.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?)",(scope,category,day,stamp,amount,delta))
                    if wallet:data["change"]=delta
        except Exception:self.fault=True

    def read(self,data):
        """Session totals by start date, CST. Platform history is a separate snapshot ledger."""
        try:
            if type(data) is not dict:raise ValueError()
            action=data.get("action")
            if action=="clear" and data=={"action":"clear","confirm":"local-costs-only"}:
                with self.db() as d:
                    for table in ("calls","runs","snapshots"):d.execute("DELETE FROM "+table)
                    self.generation+=1
                self.fault=False
                return dict(ok=True)
            if action not in ("summary","details","history"):raise ValueError()
            page=data.get("page",0)
            if not valid(page,0):raise ValueError()
            with self.db() as db:
                if action=="history":
                    records=db.execute("""SELECT scope,category,day,stamp,amount,delta FROM snapshots
                        ORDER BY stamp DESC,day DESC LIMIT 13 OFFSET ?""",(page*12,)).fetchall()
                    rows=[dict(key=r["scope"][:6],category=r["category"],day=r["day"],stamp=r["stamp"][:19],
                               amount=r["amount"],delta=r["delta"]) for r in records[:12]]
                elif action=="details":
                    run=data.get("run","")
                    if type(run) is not str or not re.fullmatch("[0-9a-f]{32}",run):raise ValueError()
                    records=db.execute("""SELECT * FROM calls WHERE run=? ORDER BY at DESC,rowid DESC
                        LIMIT 13 OFFSET ?""",(run,page*12)).fetchall()
                    rows=[dict(at=date(r["at"]),model=r["model"],method=r["method"],qty=r["qty"],out=r["output"],
                               fee=yuan(r["cost"]),custom=bool(r["custom"]),first=r["first"],device=r["device"],
                               answer=r["answer"]) for r in records[:12]]
                else:
                    days=data.get("days",7)
                    kind=data.get("kind","all")
                    if type(days) is not int or days not in (0,1,7,30) or kind not in (*GROUPS,"all"):raise ValueError()
                    since=int((datetime.now(ZONE).replace(hour=0,minute=0,second=0,microsecond=0)-
                              timedelta(days=days-1)).timestamp()*1000) if days else 0
                    cond=" WHERE r.at>=? AND (r.kind=? OR ?='all')"
                    args=(since,kind,kind)
                    roll="""SELECT r.id,r.at,r.kind,COUNT(c.id) AS calls,COALESCE(SUM(c.cost),0) AS cost,
                        SUM(CASE WHEN c.method='pending' THEN 1 ELSE 0 END) AS unknown,
                        SUM(CASE WHEN c.method='tokens' OR c.model=? THEN 1 ELSE 0 END) AS asr,
                        SUM(CASE WHEN c.custom THEN 1 ELSE 0 END) AS customs,
                        COALESCE(SUM(CASE WHEN c.model!=? THEN c.qty ELSE 0 END),0) AS chars
                        FROM runs r LEFT JOIN calls c ON c.run=r.id"""+cond+" GROUP BY r.id"
                    sums=db.execute("""SELECT kind,COUNT(*) AS sessions,SUM(cost) AS total,SUM(calls) AS n,
                        SUM(unknown) AS u FROM ("""+roll+") GROUP BY kind",(ASR,ASR,*args)).fetchall()
                    by_kind=[dict(kind=r["kind"],sessions=r["sessions"],cost=yuan(r["total"]),
                                  n=r["n"],pending=r["u"]) for r in sums]
                    records=db.execute(roll+" ORDER BY r.at DESC,r.rowid DESC LIMIT 13 OFFSET ?",
                                       (ASR,ASR,*args,page*12)).fetchall()
                    rows=[dict(id=r["id"],at=date(r["at"]),kind=r["kind"],calls=r["calls"],pending=r["unknown"],
                               asr=r["asr"],chars=r["chars"],custom=r["customs"]>0,fee=yuan(r["cost"])) for r in records[:12]]
                    return dict(ok=True,rows=rows,more=len(records)>12,groups=by_kind,
                                total=yuan(sum(r["total"] for r in sums)),pending=sum(r["u"] for r in sums),fault=self.fault)
                return dict(ok=True,rows=rows,more=len(records)>12,fault=self.fault)
        except Exception:return dict(ok=False,message="无法读取本机分账，请检查磁盘空间与写入权限。原记录未被替换。")
