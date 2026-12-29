"""Read a chosen saved analysis only outside a game, via the already selected lobby output."""
import hashlib
import re
import threading
import time
import uuid
import conversation_link as link
import deep

KEYS = {
    "verdict":"line why plan tempo", "fight":"role stand enter steps combos leave",
    "items":"next swap skip note", "foes":"rows", "team":"line rows",
    "augments":"now want avoid", "deaths":"line fix drill",
    "sum":"line why", "turns":"rows", "build":"line next", "next":"rules drill",
}
INNER = "who clock what better when name vs why how answer chance seq note".split()
PREFIX = {"swap":"替换思路","skip":"不建议购买","avoid":"需要避开","leave":"撤退条件","drill":"练习","fix":"改进"}


def words(obj):
    if isinstance(obj,list):return "。".join(filter(None,(words(x) for x in obj)))
    if isinstance(obj,dict):return "，".join(filter(None,(words(obj.get(k)) for k in INNER)))
    return re.sub(r"\s+"," ",obj.strip()).strip("。 ，") if isinstance(obj,str) else ""


def passage(row,section):
    if not row or section not in (*KEYS,"all","summary"):raise link.RelayError("请选择一条有效记录。")
    content=[]
    for key,fields in KEYS.items():
        part=row["secs"].get(key)
        if not part or section not in ("all","summary",key):continue
        parts=[]
        for k in fields.split():
            if section=="summary" and k not in ("line","fix","role","note","drill","now"):continue
            body=words(part.get(k))
            if body:parts.append((PREFIX[k]+"，" if k in PREFIX else "")+body)
        if parts:content.append(deep.NAMES[key]+"。"+"。".join(parts)+"。")
    text="".join(content)
    if not text or len(text)>16000 or link.PRIVATE.search(text):
        raise link.RelayError("该段无可朗读内容、过长或含敏感信息，请更换段落。")
    return text


def chunks(text):
    while len(text)>104:
        cut=max([text.rfind(c,38,101) for c in "。！？；"]+[-1])
        if cut<0:cut=max([text.rfind(c,38,101) for c in "，、 "]+[0])
        size=cut+1 if cut>0 else 100
        yield text[:size]
        text=text[size:]
    if text:yield text


class Reader:
    def __init__(self,app):
        self.a=app
        self.lock=threading.RLock()
        self.job=self.rid=self.message=""

    def state(self):
        return dict(busy=bool(self.job),rid=self.rid,message=self.message)

    def _plan(self,d):
        a=self.a
        if a.lobby_blocked():raise link.RelayError("只在局外朗读。")
        row=a.deep.shelf.get(d["rid"])
        text=passage(row,d["section"])
        state=a.room_sound.view(a.cfg,a.voice)
        owner=a.linked.owner
        mode=owner["mode"] if owner else state["resolved"]
        session=a.linked.session if owner else a.room_audio.options(a.cfg,a.voice,a.room_sound.session)["_session"]
        account=session.get()[0] if mode=="cloud" else None
        actor=a.room_audio.actor(a.cfg)
        if owner and owner["actor"]!=actor:raise link.RelayError("局外角色已变化，请重新连接。")
        if mode not in ("indextts25","cloud"):raise link.RelayError("局外当前为文字或提示音，请先选本地角色或云端语音。")
        if not a.cfg.get("voice_enabled") or a.voice.off or not state["endpoint"]["ready"]:
            raise link.RelayError("请先打开语音并选好局外输出设备。")
        if mode=="cloud" and not account:raise link.RelayError("请先到局外聊天确认云端音色与费用。")
        if mode=="cloud" and a.route.cloud.unsafe(text):raise link.RelayError("内容不适宜交给云端语音。")
        label=account.label if account else "本地 IndexTTS"
        pin=hashlib.sha256(repr((row["id"],d["section"],text,mode,actor,state["effective"],state["preset"],
            label,id(account),a.linked.generation,a.voice.mute_epoch,a.voice.input_stop)).encode()).hexdigest()
        public=dict(ok=True,revision=pin,chars=len(text),label=label,cloud=mode=="cloud",text=text)
        direct=dict(tts_engine=mode,_session=session)
        return public,direct

    def control(self,d):
        a=self.a
        with self.lock:
            if d=={"action":"stop"}:
                if self.job:
                    a.cancel_chat(self.job)
                    self.message="已停止朗读。"
                return dict(ok=True,message=self.message)
            if d.get("action")=="preview":return self._plan(d)[0]
            if self.job or a.lounge.busy or a.linked.busy.locked() or a.voice.cur or a.voice.queue or a.room_sound.wait_job:
                raise link.RelayError("请先结束当前发言或等待语音空闲。")
            p,options=self._plan(d)
            if (d.get("action")!="play" or d.get("revision")!=p["revision"] or d.get("confirm") is not True
                    or p["cloud"] and d.get("cost") is not True):
                raise link.RelayError("请核对本次内容、局外音色和费用后再播放。")
            job=self.job="read-"+uuid.uuid4().hex
            self.rid=d["rid"]
            self.message="正在准备朗读…"
            options["_bill"]=a.linked.bill_for_chat() or getattr(a.lounge,"receipt",None) or "desk"
            a.voice.desk_job=job
            threading.Thread(target=self._read,args=(dict(d),job,p,options),daemon=True,name="saved-analysis").start()
            return dict(ok=True,message="已提交朗读。")

    def _read(self,d,job,p,direct):
        a=self.a
        pieces=list(chunks(p["text"]))
        def valid():
            return (a.voice.desk_job==job and job not in a.voice.cancelled and not a.lobby_blocked()
                    and not a.stop.is_set() and self._plan(d)[0]["revision"]==p["revision"])
        try:
            for i,piece in enumerate(pieces,1):
                if not valid():raise InterruptedError()
                self.message=f"正在朗读第 {i} / {len(pieces)} 段"
                done=threading.Event()
                marker={"done":done,"played":False}
                if not a.room_sound.request(a.cfg,a.voice,piece,job,direct=dict(direct,_reading=marker)):
                    raise InterruptedError()
                until=time.monotonic()+160
                while not done.wait(.15):
                    if (a.lobby_blocked() or job in a.voice.cancelled or a.voice.desk_job!=job or a.stop.is_set()
                            or time.monotonic()>=until):raise InterruptedError()
                    if (a.room_sound.wait_job!=job and not any(e and e.get("job")==job for e in
                            [a.voice.cur,*a.voice.queue]) and not done.is_set()):raise InterruptedError()
                if not marker["played"]:raise InterruptedError()
            self.message="已播完所选内容。"
        except Exception:
            a.cancel_chat(job)
            if self.message!="已停止朗读。":self.message="朗读已中止，请检查局外音色、设备或对局状态。"
        finally:
            with self.lock:
                if a.voice.desk_job==job:
                    a.voice.desk_job=""
                    if a.room_sound.borrowed and not a.lounge.enabled and not a.linked.owner:a.room_sound.end(a.cfg)
                if self.job==job:self.job=""
