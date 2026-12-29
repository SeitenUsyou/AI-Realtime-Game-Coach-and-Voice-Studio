"""盯对手：谁最危险、防他哪一招、什么时候变强了。

只用计分板上人人看得到的等级、装备、击杀和阵亡，按本机规则当场判断，不等 AI。
不推算任何人的技能或召唤师技能冷却。watch.json 是手写的“每个英雄最该防什么、怎么躲”。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
GAP = {"少": 100, "标准": 50, "多": 28}  # 常规提醒间隔
# 两个重点对手的六级、装备变化可提前一次，连续变化仍受常规间隔限制。
EARLY_GAP = {"少": 35, "标准": 18, "多": 12}
GRACE = 12       # 到达下一个正常播报时机后，给忙碌的语音队列留一点时间
BACK_TTL = 9     # “出门先防”只在刚复活时有意义
SAME = 330       # 同一个人的同一件事，多少秒内不重复
CARRY_TAGS = ("Marksman", "Mage", "Assassin")
# 做出来以后打法要跟着变的装备。第二项：all 谁都说；ap / ad 只在你主要打法术 / 普攻时说；heal 只在你靠回血时说；carry 只在他是输出时说
ITEMS: Dict[str, Tuple[str, str]] = {
    "中娅沙漏": ("all", "能变金身两秒半，大招等金身结束再放"),
    "守护天使": ("all", "死了会原地复活，打倒后先别走开"),
    "无尽之刃": ("carry", "普攻一下疼很多，别站着跟对方对射"),
    "灭世者的死亡之帽": ("carry", "法术伤害涨一大截，血不满就别让对方打到"),
    "巫妖之祸": ("carry", "放完技能那下普攻特别疼，别让对方贴脸"),
    "影焰": ("carry", "你残血时会打得更疼，血少早点退"),
    "风暴狂涌": ("carry", "吃满一套还会再炸一下，血不满先退"),
    "收集者": ("all", "你只剩一丝血时会被直接处决，早点退"),
    "破败王者之刃": ("carry", "血厚也怕这件，贴上来还会偷你的移速，保持距离"),
    "斯特拉克的挑战护手": ("all", "快死时会冒出一层厚护盾，留个技能收尾"),
    "不朽盾弓": ("carry", "快死时会冒出一层护盾，留个技能收尾"),
    "幽梦之灵": ("carry", "能突然跑得很快，别落单"),
    "夜之锋刃": ("all", "身上那层盾能挡一个技能，先用小技能点掉"),
    "女妖面纱": ("all", "身上那层盾能挡一个技能，先用小技能点掉"),
    "水银弯刀": ("all", "能解掉一次控制，别指望一个控制留住人"),
    "瑞莱的冰晶节杖": ("carry", "技能都带减速，被打中就难跑，站远一点"),
    "疾射火炮": ("carry", "有一下普攻能打得特别远，往后多站半步"),
    "鬼索的狂暴之刃": ("carry", "站着打越久越疼，别跟对方拖"),
    "海克斯科技火箭腰带": ("carry", "能往前冲一小段，距离要多留一点"),
    "莫雷洛秘典": ("heal", "被打中后你回血会少四成，别指望靠回血撑住"),
    "炼金朋克链锯剑": ("heal", "被打中后你回血会少四成，别指望靠回血撑住"),
    "凡性的提醒": ("heal", "被打中后你回血会少四成，别指望靠回血撑住"),
    "荆棘之甲": ("ad", "普攻打上去自己也掉血，先打别人"),
    "兰顿之兆": ("ad", "护甲高了，普攻打过去不划算，先打别人"),
    "冰霜之心": ("ad", "护甲高了，还会拖慢你的普攻，先打别人"),
    "振奋盔甲": ("ap", "魔抗高了，法术打过去不疼，先打别人"),
    "自然之力": ("ap", "魔抗高了，法术打过去不疼，先打别人"),
    "败魔": ("ap", "有挡法术的盾，先打别人"),
    "狂徒铠甲": ("all", "不挨打时回血飞快，别留残血放人走"),
}


# 显示的是本局携带的召唤师技能，绝不由英雄等级推断技能已经施放或可以使用。
SPELL_SHORT = {"标记（雪球）":"雪球","标记":"雪球","幽灵疾步":"疾跑","治疗术":"治疗","引燃":"点燃"}
SPELL_ACTION = {
    "雪球":"别和被标记的队友站一起", "虚弱":"留一段爆发，别一次交完",
    "净化":"控制分开交", "闪现":"留意突然贴脸", "屏障":"留一段伤害收尾",
    "点燃":"残血及时退", "治疗":"留意抬血反打", "疾跑":"别在空地拉长追逐",
    "传送":"留意绕后", "惩戒":"争资源时盯住他的位置",
}
SPECIAL = {"Elise":"形态","Jayce":"形态","Nidalee":"形态","Karma":"强化","Udyr":"姿态"}


def spell_pair(p):
    raw = p.get("spells") or []
    return [str(v or "")[:20] for v in (list(raw)+["",""])[:2]]


def spoken_spells(pair):
    return list(dict.fromkeys(SPELL_SHORT.get(v,v) for v in pair if v and v != "未知"))


def spell_warning(pair):
    names=spoken_spells(pair)
    return next((tip for k,tip in SPELL_ACTION.items() if k in names),"")


class EnemyCues:
    """提示由本局公开信息驱动。进入游戏、升级、召唤师技能发生稳定变化时重新评估。"""
    def __init__(self):
        self.previous = {}
        self.changed = {}
        self.six_at = {}
        self.pending = {}
        self.started = False
        self.last = -999.
        self.last_notice = {}
        self.order = []

    def sample(self, order, t, watch):
        # 未知英雄或重复英雄无法仅凭英雄编号区分，保留面板，跳过有歧义的口播。
        ids = [p["id"] for p in order]
        visible = {p["id"]:p for p in order if p["id"] and ids.count(p["id"])==1}
        for key, event in list(self.pending.items()):
            if key not in visible or t-event["at"] > 14 or t < event["at"]:
                del self.pending[key]
        for cid,p in visible.items():
            pair = tuple(spell_pair(p))
            before=self.previous.get(cid)
            self.previous[cid]=(p["level"], pair)
            if not before:
                continue
            if before[0] < 6 <= p["level"] and not watch.info(cid).get("n6") and watch.info(cid).get("ult"):
                self.six_at[cid]=t
                self.pending[cid]={"kind":"six","at":t}
            # 同一组技能仅顺序对调、接口暂时为空、或短暂改名，都不触发更换播报。
            if pair != before[1]:
                self.changed.pop(cid,None)
                if all(pair) and all(before[1]) and sorted(spoken_spells(pair))!=sorted(spoken_spells(before[1])):
                    self.changed[cid]=(pair,t)
                if self.pending.get(cid,{}).get("kind")=="swap":self.pending.pop(cid,None)
            change=self.changed.get(cid)
            if change and change[0]==pair and t-change[1]>=3:
                self.changed.pop(cid,None)
                if cid not in self.pending:self.pending[cid]={"kind":"swap","at":t}
        self.order=list(visible.values())

    def choose(self, watch, t, freq, dead):
        if dead or t<10 or t-self.last<{"少":14,"多":6}.get(freq,9):
            return None
        alive=[p for p in self.order if not p["dead"]]
        for kind in ("six","swap","intro"):
            if kind=="intro" and self.started:continue
            for p in alive:
                cid=p["id"]
                if kind!="intro" and self.pending.get(cid,{}).get("kind")!=kind:continue
                pair=spell_pair(p)
                names=spoken_spells(pair)
                if not names and kind!="six":continue
                if kind=="six" and (p["level"]<6 or t<self.pending[cid]["at"]):continue
                if kind=="swap" and (freq=="少" or t-self.last_notice.get(cid,-999.)<30):continue
                champ=p["champ"]
                both="和".join(names)
                info=watch.info(cid)
                if kind=="six":
                    lead="到六级了" if p["level"]==6 else "过六级了"
                    tip=info["ult"]
                    if "大招" not in tip:tip="留意大招，"+tip
                    text=champ+lead+"，"+("带"+both+"，" if both else "")+tip+"。"
                else:
                    action=spell_warning(pair)
                    if kind=="intro" and p["level"]>=6 and info["ult"] and not info.get("n6"):
                        action=info["ult"]
                    text=champ+("现在带" if kind=="swap" else "带")+both+("，"+action if action else "")+"。"
                return {"id":cid,"text":text,"kind":kind,"champ":champ}
        return None

    def acknowledge(self, event, t):
        cid=event["id"]
        self.pending.pop(cid,None)
        self.started=True
        self.last=t
        self.last_notice[cid]=t

    def view(self,p,t,watch):
        cid=p["id"]
        info=watch.info(cid)
        skills=(watch.data.champs.get(cid) or {}).get("s") or []
        ult=skills[3].get("n","") if len(skills)>=4 else ""
        special=SPECIAL.get(cid,"")
        six=self.six_at.get(cid)
        fresh=six is not None and 0<=t-six<14
        pair=spell_pair(p)
        label=special or ("刚到六级" if fresh and p["level"]==6 else "留意大招" if p["level"]>=6 else "六级前")
        return {"spells":pair,"ult_name":ult,"ult_kind":label,"ult_tip":info.get("ult",""),
                "summoner_tip":spell_warning(pair),"just_six":fresh,"special":bool(special)}


class Watcher:
    def __init__(self, data: Any, folder: Path = HERE):
        self.data = data
        self.table: Dict[str, Dict[str, Any]] = json.loads((folder / "watch.json").read_text(encoding="utf-8"))
        self.reset()

    def reset(self) -> None:
        self.top = ""            # 现在最该盯的人（英雄编号）
        self.lead_since: Tuple[str, float] = ("", 0.0)
        self.waiting: List[Dict[str, Any]] = []
        self.told: Dict[str, float] = {}
        self.last_said = -999.0
        self.last_priority = -999.0
        self.level: Dict[str, int] = {}
        self.have: Dict[str, set] = {}
        self.live: set = set()
        self.focus: set = set()
        self.dead = False
        self.rank: List[Dict[str, Any]] = []
        self.log: List[str] = []
        self.opened = False
        self.cues = EnemyCues()

    # ---- 判断
    def info(self, cid: str) -> Dict[str, Any]:
        if cid in self.table:
            return self.table[cid]
        c = self.data.champs.get(cid) or {}  # 新出的英雄还没有手写的，用官方提示，没有就不说
        return {"w": 2, "k": "R", "how": re.split(r"[。！]", (c.get("foe") or [""])[0])[0][:40], "ult": "", "n6": 1}

    def bigs(self, p: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [i for i in p["items"] if (self.data.items.get(i["id"]) or {}).get("t", 0) >= 2000]

    def score(self, p: Dict[str, Any], hits: Dict[str, int]) -> float:
        worth = sum((self.data.items.get(i["id"]) or {}).get("t", 0) for i in p["items"]) / 1000
        tags = (self.data.champs.get(p["id"]) or {}).get("tags") or []
        s = 0.55 * p["k"] - 0.3 * p["d"] + 0.1 * p["a"] + 0.45 * worth + 0.5 * p["level"] + 1.1 * self.info(p["id"])["w"] + 1.3 * min(3, hits.get(p["champ"], 0))
        return s + (0.8 if tags and tags[0] in CARRY_TAGS else 0)

    def hurts(self, iid: str) -> bool:
        st = (self.data.items.get(iid) or {}).get("st") or {}
        return any(float(st.get(k) or 0) > 0 for k in ("FlatPhysicalDamageMod", "FlatMagicDamageMod", "FlatCritChanceMod"))

    def carry(self, p: Dict[str, Any]) -> bool:
        tags = (self.data.champs.get(p["id"]) or {}).get("tags") or [""]
        return tags[0] in CARRY_TAGS or (tags[0] == "Fighter" and p["k"] >= p["d"])

    def why(self, p: Dict[str, Any], hits: Dict[str, int]) -> str:
        n, L = len(self.bigs(p)), []
        if p["k"] >= 3 and p["k"] > p["d"]:
            L.append(f"{p['k']}杀{p['d']}死")
        if hits.get(p["champ"], 0) >= 2:
            L.append(f"最近杀了你{hits[p['champ']]}次")
        if n >= 2:
            L.append(f"{n}件大件")
        return "，".join(L[:2])

    # ---- 每秒看一眼
    def feed(self, s: Dict[str, Any], tr: Any, me_type: str, heals: bool) -> None:
        t, me, en = s["t"], s["me"], s["enemies"]
        if not en:
            self.cues.sample([], t, self)
            self.waiting.clear()
            self.rank.clear()
            self.live.clear()
            self.focus.clear()
            self.lead_since = ("", t)
            self.dead = me["dead"] > 0
            return
        hits: Dict[str, int] = {}
        for d in tr.deaths[-3:]:
            for w in d["by"][:1]:
                hits[w] = hits.get(w, 0) + 1
        ranked = sorted(en, key=lambda p: -self.score(p, hits))
        best = ranked[0]
        cur = next((p for p in en if p["id"] == self.top), None)
        if not cur:
            self.top, cur = best["id"], best
        elif best["id"] != self.top and self.score(best, hits) > self.score(cur, hits) + 1.6:
            if self.lead_since[0] != best["id"]:
                self.lead_since = (best["id"], t)
            elif t - self.lead_since[1] >= 5:
                self.top, cur = best["id"], best
                if t > 150:
                    self._add("top", best, f"现在改盯{best['champ']}，{self.info(best['id'])['how']}。", 5, t)
        else:
            self.lead_since = ("", t)

        order = [cur] + [p for p in ranked if p["id"] != cur["id"]]
        self.cues.sample([cur]+[p for p in ranked if p is not cur], t, self)
        live = [p for p in order if not p["dead"]]
        self.live = {p["id"] for p in live}
        self.focus = {p["id"] for p in live[:2]}
        bigs = {p["id"]: self.bigs(p) for p in en}
        owned = {cid: {b["n"] for b in items} for cid, items in bigs.items()}
        dead_now = me["dead"] > 0
        # 先撤销不再成立的提示，再接收新事件，避免旧的等级差占住同一个去重键。
        enemies = {p["id"]: p for p in en}
        self.waiting = [w for w in self.waiting if w["id"] in enemies and
                        self._valid(w, enemies[w["id"]], me, owned[w["id"]])]
        if t >= 110 and not self.opened:
            self.opened = True
            if not any(k.startswith(cur["id"] + "|") for k in self.told):
                self._add("top", cur, f"这局先盯{cur['champ']}，{self.info(cur['id'])['how']}。", 5, t)
        for p in en:
            i, cid = self.info(p["id"]), p["id"]
            was = self.level.get(cid, p["level"])
            self.level[cid] = p["level"]
            if was < 6 == p["level"] and i["ult"] and not i.get("n6"):
                self._add("six", p, f"{p['champ']}到六级了，{i['ult']}。", i["w"], t)
            lead = p["level"] - me["level"]
            if cid == self.top and cid in self.live and lead >= 2 and p["level"] >= 6:
                self._add("ahead", p, f"{p['champ']}比你高{'两' if lead == 2 else lead}级，先别跟他单挑，{i['how']}。", 3, t, str(lead))
            big = bigs[cid]
            names, had = owned[cid], self.have.get(cid)
            self.have[cid] = names
            if had is None:
                continue
            for n in sorted(names - had):
                kind, tip = ITEMS.get(n, ("", ""))
                fit = kind == "all" or (kind == "carry" and self.carry(p)) or kind == me_type or (kind == "heal" and heals)
                if tip and fit:
                    self._add("item", p, f"{p['champ']}有{n}了，{tip}。", 4, t, n)
                elif p in order[:2] and self.hurts(next(b["id"] for b in big if b["n"] == n)) and 2 <= sum(self.hurts(b["id"]) for b in big) <= 4:
                    self._add("item", p, f"{p['champ']}有{n}了，伤害装成型，血不满先别碰。", 3, t, n)

        if self.dead and not dead_now and t > 100:  # 刚复活：出门前提一句现在防谁
            opts = [(p, k) for p in live[:3] for k in (("how", "ult") if p["level"] >= 6 and not self.info(p["id"]).get("n6") else ("how",))]
            pick = next(((p, k) for p, k in opts if self.info(p["id"])[k] and t - self.told.get(f"{p['id']}|{k}", -999) >= SAME), None)
            if pick:
                p, k = pick
                self._add("back", p, f"出门先防{p['champ']}，{self.info(p['id'])[k]}。", 4, t, k)
        self.dead = dead_now

        self.rank = [{"id": p["id"], "champ": p["champ"], "level": p["level"], "dead": p["dead"], "why": self.why(p, hits), **self.tips(p)} for p in (live or order)[:2]]

    def _valid(self, w: Dict[str, Any], p: Dict[str, Any], me: Dict[str, Any], owned: set) -> bool:
        """装备可以在阵亡期间买，保留到复活再说。其余提醒跟随当前局面。"""
        kind, cid = w["kind"], p["id"]
        if kind == "item":
            return w["what"] in owned
        if kind == "six":
            return p["level"] == 6
        if kind == "back":
            return not me["dead"] and cid in self.live
        if kind == "ahead":
            return cid == self.top and cid in self.live and p["level"] >= 6 and str(p["level"] - me["level"]) == w["what"]
        return cid == self.top

    def tips(self, p: Dict[str, Any]) -> Dict[str, Any]:
        i, c = self.info(p["id"]), self.data.champs.get(p["id"]) or {"s": []}
        spell = lambda k: next((x for q, x in zip("QWER", c["s"]) if q == k), {})
        a, r = spell(i["k"]), spell("R")
        ult = i["ult"] if p["level"] >= 6 or i.get("n6") else ""
        alert = [f"{b['n']}：{ITEMS[b['n']][1]}" for b in self.bigs(p) if ITEMS.get(b["n"], ("",))[0] in ("all", "carry")]
        return {"how": i["how"], "skill": a.get("n", ""), "icon": a.get("i", ""), "ult": ult, "ult_name": r.get("n", ""), "ult_icon": r.get("i", ""), "items": alert[-2:]}

    def _add(self, kind: str, p: Dict[str, Any], text: str, weight: float, t: float, what: str = "") -> None:
        key = f"{p['id']}|{ {'six': 'ult', 'top': 'how', 'ahead': 'ahead', 'item': 'item' + what, 'back': what}[kind] }"
        if t - self.told.get(key, -999) < SAME or any(w["key"] == key for w in self.waiting):
            return
        self.waiting.append({"kind": kind, "id": p["id"], "champ": p["champ"], "text": text, "w": weight, "t": t, "key": key, "what": what})

    def _priority(self, w: Dict[str, Any]) -> bool:
        return w["id"] in self.focus and (w["kind"] == "six" or (w["kind"] == "item" and w["w"] >= 4))

    # ---- 开口
    def next(self, t: float, freq: str, me_dead: float) -> Optional[Dict[str, Any]]:
        """现在可以说的一条。真的说了再调用 said()。"""
        gap = GAP.get(freq, GAP["标准"])
        early = EARLY_GAP.get(freq, EARLY_GAP["标准"])
        self.waiting = [w for w in self.waiting if 0 <= t - w["t"] <=
                        (BACK_TTL if w["kind"] == "back" else gap + GRACE)]
        if me_dead > 0 or t - self.last_said < early:
            return None
        options = [w for w in self.waiting if w["id"] in self.live]
        if t - self.last_said < gap:
            if t - self.last_priority < gap:
                return None
            options = [w for w in options if self._priority(w)]
        return max(options, key=lambda w: (self._priority(w), w["w"], w["id"] == self.top, w["t"]), default=None)

    def said(self, w: Dict[str, Any], t: float) -> None:
        if self._priority(w):
            self.last_priority = t
        self.told[w["key"]] = self.last_said = t
        self.waiting = [x for x in self.waiting if x["id"] != w["id"]]
        self.log = (self.log + [w["text"]])[-5:]

    def brief(self) -> str:
        """给 AI 看的一行：本机认为该盯谁、已经提醒过什么。"""
        if not self.live or not self.rank:
            return ""
        a = "；".join(f"{r['champ']}（{r['why'] or '威胁最大'}）" for r in self.rank)
        return f"本机算出现在最该盯：{a}" + ("。已经念过的对手提醒：" + " / ".join(x[:34] for x in self.log[-3:]) if self.log else "")
