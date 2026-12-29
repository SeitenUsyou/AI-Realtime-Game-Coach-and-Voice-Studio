"""Deduplicate public match events and batch the player's kills without polling a service."""
from collections import Counter
from dataclasses import dataclass
import re
import conversation_link as link
from threading import RLock

OBJECTIVES = {
    "DragonKill":"巨龙被击杀", "BaronKill":"纳什男爵被击杀", "HeraldKill":"峡谷先锋被击杀",
    "HordeKill":"虚空巢虫被击杀", "AtakhanKill":"厄塔汗被击杀", "Ace":"团灭",
}
KILL_DELAY = 30
OPTIONS = ("event_kill","event_death","event_epic","event_ace","event_augment","event_item")
DEFAULTS = dict.fromkeys(OPTIONS,True)


def terms(value):
    return [term.strip().casefold() for term in re.split(r"[,，、;；]",value) if term.strip()]


def check_rules(rules):
    """Optional literal matches and plain review topics. Never execute expressions or expand links."""
    if not isinstance(rules,dict) or set(rules)-set(OPTIONS):raise ValueError()
    result={}
    for name,pair in rules.items():
        if not isinstance(pair,dict) or set(pair)!={"only","focus"}:raise ValueError()
        for key,limit in (("only",64),("focus",120)):
            text=pair[key]
            if (not isinstance(text,str) or len(text)>limit or not text.isprintable()
                    or link.PRIVATE.search(text) or re.search(r"(?:https?://|www\.|[\w.+-]+@[\w.-]+\.\w+|[a-zA-Z0-9_-]{24,}|\d{11,})",text,re.I)):
                raise ValueError()
        only,focus=pair["only"].strip(),pair["focus"].strip()
        if only and not terms(only):raise ValueError()
        if focus or only:result[name]=dict(only=only,focus=focus)
    return result


@dataclass(frozen=True)
class Entry:
    key:str
    observed:float
    tag:object
    note:str
    clock:str


def _me(row):
    return bool(row and len(row)==3 and row[2] is True)


def _who(row):
    if not row or not row[0]:return ""
    return ("我方" if row[1] else "对方")+str(row[0])[:40]


def _stamp(t):
    return "%02d:%02d"%divmod(int(max(0,t)),60)


class Timeline:
    """In-memory buffer scoped to one match and binding. Only approved events enter the list."""
    def __init__(self):
        self.lock=RLock()
        self.reset()

    def reset(self,sid=""):
        with self.lock:
            self.sid=sid
            self.seen=set()
            self.rows=[]
            self.kill_start=None
            self.prior={}
            self.known_cards={}
            self.high_items={}
            self.credits={"kill":[],"death":[]}
            self.new=True

    def configure(self,cfg):
        with self.lock:
            self.enabled={k:cfg.get(k,True) is True for k in OPTIONS}
            try:self.rules=check_rules(cfg.get("event_rules",{}))
            except ValueError:
                self.enabled=dict.fromkeys(OPTIONS,False)
                self.rules={}
            self.rows=[r for r in self.rows if self._matches(r)]
            self._window()

    def _matches(self,r):
        tokens=terms(self.rules.get(r.key,{}).get("only",""))
        return self.enabled[r.key] and (not tokens or any(t in r.note.casefold() for t in tokens))

    def _window(self):
        self.kill_start=next((r.observed for r in self.rows if r.key=="event_kill"),None)

    def _append(self,kind,now,t,note,tag=None):
        entry=Entry("event_"+kind,now,tag,note,_stamp(t))
        if not self._matches(entry):return False
        self.rows.append(entry)
        if kind=="kill" and self.kill_start is None:self.kill_start=now
        return True

    def _lines(self):
        lines=[]
        focused=set()
        for r in self.rows:
            topic=self.rules.get(r.key,{}).get("focus","") if r.key not in focused else ""
            lines.append(r.clock+"  "+r.note+(" 〔此类事件关注："+topic+"〕" if topic else ""))
            focused.add(r.key)
        return lines

    def _ruling(self,kind,channel,now,t,note):
        if not self.enabled["event_"+kind]:return
        # The same death may arrive first in the timer, KDA or event list. Correlate by channel.
        current=self.credits[kind]
        current[:]=[r for r in current if now-r[0]<15]
        for record in current:
            if channel not in record[1]:
                record[1].add(channel)
                # A scoreboard update cannot know the victim. Let the named event satisfy a title filter later.
                if channel=="event" and not record[2]:
                    record[2]=self._append(kind,record[0],t,note)
                return
        current.append([now,{channel},self._append(kind,now,t,note)])

    def _battle(self,s,now):
        for e in s.get("events",[]):
            name=e.get("name")
            if name!="ChampionKill" and name not in OBJECTIVES:continue
            key=(e.get("id"),name,e.get("t"))
            if key in self.seen:continue
            self.seen.add(key)
            # The first poll often contains the entire history of an in-progress match.
            if self.new:continue
            t=e.get("t",s["t"])
            if name=="ChampionKill":
                if _me(e.get("killer")):
                    self._ruling("kill","event",now,t,"我击杀了"+(_who(e.get("victim")) or "对方英雄"))
                elif _me(e.get("victim")):
                    who=_who(e.get("killer"))
                    self._ruling("death","event",now,t,"我阵亡"+("，击杀者为"+who if who else "，击杀来源未确认"))
            elif self.enabled["event_ace" if name=="Ace" else "event_epic"]:
                who=_who(e.get("killer"))
                self._append("ace" if name=="Ace" else "epic",now,t,OBJECTIVES[name]+("，击杀者为"+who if who and name!="Ace" else ""))
        me=s["me"]
        if not self.new:
            for field,kind,note in (("k","kill","我新增一次击杀，目标未确认"),("d","death","我阵亡，击杀来源未确认")):
                delta=me[field]-self.prior[field]
                # Incomplete first frames and missing scoreboards may jump to the full match total.
                if 0<delta<=5:
                    for _ in range(delta):self._ruling(kind,"score",now,s["t"],note)
            if me.get("dead") and not self.prior["dead"]:
                self._ruling("death","timer",now,s["t"],"我阵亡，击杀来源未确认")
        self.prior={"k":max(me["k"],self.prior.get("k",0)),"d":max(me["d"],self.prior.get("d",0)),
                    "dead":bool(me.get("dead"))}

    def _items(self,s,data,now):
        # Only finished, purchasable shop items (excluding boots, support quests, components and transformations).
        current=Counter()
        for team,players in (("我方",s["allies"]),("对方",s["enemies"])):
            for p in players:
                label="我" if p["is_me"] else team+p["champ"]
                for it in p["items"]:
                    key=it.get("id","")
                    spec=data.items.get(key) or {}
                    if (not spec.get("buy") or spec.get("into") or spec.get("t",0)<2200 or not spec.get("f")
                            or key in data.upgrades or "Boots" in spec.get("tags",())):continue
                    current[(label,key)]+=1
        for ident,n in current.items():
            owner,key=ident
            old=self.high_items.get(ident,0)
            if n<=old:continue
            self.high_items[ident]=n
            if not self.new and self.enabled["event_item"]:
                self._append("item",now,s["t"],owner+"新增关键成装「"+data.items[key]["n"]+"」"+(" × "+str(n-old) if n-old>1 else ""))

    def _cards(self,s,cards,now):
        for index,row in enumerate(cards):
            value=row.get("took","") if row.get("sure") is True else ""
            before=self.known_cards.get(index,"")
            if before==value:continue
            self.known_cards[index]=value
            if self.new or not self.enabled["event_augment"]:continue
            queued=any(r.tag==index for r in self.rows)
            self.rows[:]=[r for r in self.rows if r.tag!=index]
            if value:self._append("augment",now,s["t"],"我确认选择了强化「"+value+"」",index)
            elif before and not queued:self._append("augment",now,s["t"],"我已撤销强化「"+before+"」的选择，不应视为已选",index)

    def observe(self,s,cards,sid,cfg,data,now):
        with self.lock:
            if not sid or sid!=self.sid:self.reset(sid)
            if not sid:return
            self.configure(cfg)
            self._battle(s,now)
            self._items(s,data,now)
            self._cards(s,cards,now)
            self.new=False
            self._window()

    def remaining(self,now):
        if self.kill_start is None:return 0
        return max(0,self.kill_start+KILL_DELAY-now)

    def batch(self,now,*,manual=False):
        with self.lock:
            if not manual and self.remaining(now)>0:return []
            return self._lines()

    def done(self,lines):
        with self.lock:
            if not lines or self._lines()[:len(lines)]!=lines:return
            del self.rows[:len(lines)]
            self._window()

    def status(self,now):
        with self.lock:
            return dict(count=len(self.rows),seconds=int(self.remaining(now)+.999),kill=self.kill_start is not None)
