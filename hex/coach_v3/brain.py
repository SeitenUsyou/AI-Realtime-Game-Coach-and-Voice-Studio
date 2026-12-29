# -*- coding: utf-8 -*-
"""教练的脑子：读懂局面、算装备、决定说不说、组织发给 Gemini 的内容。

这里不碰键盘、屏幕、网络和声音，所以每条规则都能单独测试。
数据只来自官方本地接口已经给玩家看的信息，不推算敌方技能冷却。
"""
from __future__ import annotations

try:
    from voice_v2.moods import MOODS, split_tag
except ModuleNotFoundError:
    from moods import MOODS, split_tag

import difflib
import json
import re
import statistics
import time
from collections import Counter, deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

if __package__:
    from .item_upgrades import upgrade_pairs, pending_ids, pending_items, purchase_id, route_hint, obsolete_purchase
else:
    from item_upgrades import upgrade_pairs, pending_ids, pending_items, purchase_id, route_hint, obsolete_purchase

HERE = Path(__file__).resolve().parent
SLOTS = ("Q", "W", "E", "R")
DEFAULT_KEYS = {"Q":"Q","W":"W","E":"E","R":"R","S1":"D","S2":"F"}
MODE_CN = {
    "KIWI": "海克斯大乱斗", "ARAM": "极地大乱斗", "CLASSIC": "召唤师峡谷", "SWIFTPLAY": "快速模式",
    "CHERRY": "斗魂竞技场", "URF": "无限火力", "ARURF": "无限乱斗", "ULTBOOK": "终极魔典",
    "NEXUSBLITZ": "极限闪击", "PRACTICETOOL": "训练模式", "TUTORIAL": "教程",
}
ARAM_LIKE = ("KIWI", "ARAM")
AUGMENT_LEVELS = (3, 7, 11, 15)
HEALERS = {
    "Soraka", "Sona", "Nami", "Yuumi", "Milio", "Seraphine", "Vladimir", "Aatrox", "DrMundo", "Swain", "Sylas",
    "Warwick", "Briar", "Fiddlesticks", "Senna", "Trundle", "Olaf", "Fiora", "Illaoi", "Volibear", "Nasus",
    "Zaahen", "Belveth", "Samira", "Viego", "Ivern", "Taric", "Renata", "Gwen", "Irelia",
}
# 这些英雄的技能点规则特殊，不提醒加点
ODD_SKILLS = {"Aphelios", "Elise", "Jayce", "Nidalee", "Karma", "Udyr", "Hwei"}
AP_FIGHTER = {"Gwen", "Mordekaiser", "Rumble", "Lillia", "Singed", "Teemo", "Sylas", "Swain", "Vladimir", "Diana", "Volibear", "Shyvana"}


# ---------------------------------------------------------------- 静态数据
class Data:
    def __init__(self, folder: Path = HERE):
        self.guides: Dict[str, Dict[str, Any]] = json.loads((folder / "guides.json").read_text(encoding="utf-8"))
        got = []
        for p in (folder / "game_data.json", folder / "data" / "game_data.json"):  # 随包带的，和后来换版本时下载的
            try:
                got.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        self.load(max(got, key=lambda g: [int(x) for x in re.findall(r"\d+", g["version"])]))

    def load(self, g: Dict[str, Any]) -> None:
        self.version = g["version"]
        self.items: Dict[str, Dict[str, Any]] = g["items"]
        self.champs: Dict[str, Dict[str, Any]] = g["champs"]
        self.augments: Dict[str, str] = g["augments"]
        for cid, c in self.champs.items():  # 新出的英雄还没有手写指导：先给官方提示，不编
            if cid not in self.guides:
                tips = c.get("ally") or ["先看下面的技能说明"]
                self.guides[cid] = {"role": "新英雄", "core": tips[0][:48], "order": ["Q", "W", "E"], "combos": [], "fight": " ".join(tips[:2])[:120], "safe": "", "wrong": " ".join(c.get("foe") or [])[:80], "drill": []}
        self.by_name = {c["n"]: cid for cid, c in self.champs.items()}
        self.by_title = {c["t"]: cid for cid, c in self.champs.items()}
        self.by_key = {c["k"]: cid for cid, c in self.champs.items()}
        self.alias: Dict[str, str] = {"峡谷制造者": "裂隙制造者", **g.get("alias", {})}  # 国服客户端和官方数据表里叫法不同的
        self.item_names: Dict[str, List[str]] = {}
        for iid, it in self.items.items():
            self.item_names.setdefault(it["n"], []).append(iid)
        self.upgrades = upgrade_pairs(self)

    def champ_id(self, raw: str = "", name: str = "") -> str:
        cid = str(raw or "").rsplit("_", 1)[-1]
        if cid in self.champs:
            return cid
        low = {k.lower(): k for k in self.champs}
        if cid.lower() in low:
            return low[cid.lower()]
        return self.by_name.get(name) or self.by_title.get(name) or ""

    def find_item(self, name: str, alt_series: bool = False) -> str:
        """中文名 → 物品编号。写错一两个字也能对上；对不上返回空，绝不乱猜。"""
        name = re.sub(r"[（(].*?[)）]|[\s·:：]+", "", str(name or ""))
        ids = self.item_names.get(name) or self.item_names.get(self.alias.get(name, ""))
        if not ids:
            near = difflib.get_close_matches(name, self.item_names, n=1, cutoff=0.78)
            if not near:
                return ""
            ids = self.item_names[near[0]]
        ids = sorted(ids, key=len)
        if alt_series:
            for i in ids:
                if len(i) == 6:
                    return i
        return ids[0]


def key_text(text: str, keys: Dict[str, str]) -> str:
    """手册里写的是官方 QWER，显示和朗读时换成玩家自己的键。"""
    return re.sub(r"[QWER]", lambda m: keys.get(m.group(0), m.group(0)), str(text or ""))


def guide_view(data: Data, cid: str, keys: Dict[str, str], haste: float = 0, levels: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    c, g = data.champs.get(cid), data.guides.get(cid)
    if not c or not g:
        return {}
    k = lambda s: key_text(s, keys)
    skills = []
    for slot, s in zip(SLOTS, c["s"]):
        lv = int((levels or {}).get(slot, 0) or 0)
        cd = s["cd"][min(max(lv, 1), len(s["cd"])) - 1] if s["cd"] else 0
        skills.append({"slot": slot, "key": keys.get(slot, slot), "name": s["n"], "desc": s["d"], "range": s["r"],
                       "cd": round(cd * 100.0 / (100.0 + max(0.0, haste)), 1), "lv": lv, "icon": s["i"]})
    return {
        "id": cid, "name": c["n"], "title": c["t"], "role": g["role"], "tags": c["tags"], "diff": c["diff"], "core": k(g["core"]),
        "order": [keys.get(x, x) for x in g["order"]], "order_slots": g["order"],
        "combos": [{"name": k(x["name"]), "seq": [k(t) for t in x["seq"]], "note": k(x["note"])} for x in g["combos"]],
        "fight": k(g["fight"]), "safe": k(g["safe"]), "wrong": k(g["wrong"]), "drill": [k(d) for d in g["drill"]],
        "skills": skills, "passive": {"name": c["pn"], "desc": c["pd"], "icon": c["pi"]},
    }


# ---------------------------------------------------------------- 实时局面
def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _pname(p: Dict[str, Any]) -> str:
    riot=str(p.get("riotId") or "")
    if riot:return riot
    game=str(p.get("riotIdGameName") or "")
    tag=str(p.get("riotIdTagLine") or "")
    summoner=str(p.get("summonerName") or "")
    if game and tag:return game+"#"+tag
    return summoner if "#" in summoner else game or summoner


# 显示名遵循 refdata.SPELLS。只匹配完整名称和已知资源键，不根据英雄猜法术。
_SUMMONERS = {
    "闪现": ("閃現", "Flash", "SummonerFlash"),
    "净化": ("淨化", "Cleanse", "SummonerBoost", "SummonerCleanse"),
    "虚弱": ("虛弱", "Exhaust", "SummonerExhaust"),
    "幽灵疾步": ("幽靈疾步", "疾跑", "鬼步", "Ghost", "SummonerHaste", "SummonerGhost"),
    "治疗术": ("治療術", "治疗", "治療", "Heal", "SummonerHeal"),
    "清晰术": ("清晰術", "清晰", "Clarity", "SummonerMana", "SummonerClarity"),
    "引燃": ("点燃", "點燃", "Ignite", "SummonerDot", "SummonerIgnite"),
    "屏障": ("光盾", "Barrier", "SummonerBarrier"),
    "传送": ("傳送", "Teleport", "SummonerTeleport", "Unleashed Teleport", "解封的传送", "SummonerTeleportUpgrade"),
    "惩戒": ("懲戒", "重击", "重擊", "Smite", "SummonerSmite", "Chilling Smite", "Challenging Smite",
            "Unleashed Smite", "Primal Smite", "S5_SummonerSmitePlayerGanker", "S5_SummonerSmiteDuel"),
    "标记（雪球）": ("标记", "標記", "雪球", "标记/突进", "标记/冲刺", "标记/突袭", "标记（突进）", "标记(雪球)",
                  "Mark", "Mark/Dash", "Snowball", "SummonerSnowball", "SummonerSnowballFollowup",
                  "SummonerSnowballDash", "SummonerSnowball2", "SummonerMark"),
}
_SUMMONER_NAMES = {alias.casefold().replace(" ", ""): label
                   for label, aliases in _SUMMONERS.items() for alias in (label, *aliases)}


def _spell_field(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 128:
        return ""
    key = re.sub(r"\s+", "", value).casefold().replace("／", "/")
    raw = re.fullmatch(r"(?:(?:generatedtip_)?(?:summonerspell|spell)_|game_spell_)?"
                       r"(summoner[a-z0-9]+|s5_summonersmite[a-z]+)(?:_displayname|_name)?", key)
    return _SUMMONER_NAMES.get(raw[1] if raw else key, "")


def summoner_name(spell: Any) -> str:
    """保留原槽位。两种已知名称互相矛盾时只显示未知。"""
    if not isinstance(spell, dict):
        return _spell_field(spell)
    labels = {_spell_field(spell.get(k)) for k in ("displayName", "rawDisplayName")} - {""}
    return next(iter(labels)) if len(labels) == 1 else ""


def ultimate_name(data: Data, cid: str) -> str:
    """英雄资料表的第四项，仅表示技能名，不表示已学、已放或可用。"""
    skills = (data.champs.get(cid) or {}).get("s")
    if not isinstance(skills, (list, tuple)) or len(skills) < 4 or not isinstance(skills[3], dict):
        return ""
    name = skills[3].get("n")
    return name.strip() if isinstance(name, str) else ""


if __package__:
    from .match_session import game_number
else:
    from match_session import game_number


def parse_live(raw: Dict[str, Any], data: Data) -> Dict[str, Any]:
    """官方 allgamedata → 教练用的局面。缺字段时给空值，不报错。"""
    gd, act = raw.get("gameData") or {}, raw.get("activePlayer") or {}
    stats, ab = act.get("championStats") or {}, act.get("abilities") or {}
    me_name = _pname(act)
    players = raw.get("allPlayers") or []
    # 同名不同标签的两位玩家不能相互替代。名字不唯一时等待下一帧接口。
    direct=[p for p in players if me_name and _pname(p)==me_name]
    if not direct:
        direct=[p for p in players if me_name and _pname(p).split("#")[0]==me_name.split("#")[0]
                and ("#" not in me_name or "#" not in _pname(p))]
    mine = direct[0] if len(direct)==1 else {}
    team = mine.get("team")

    def pack(p: Dict[str, Any]) -> Dict[str, Any]:
        sc, sp = p.get("scores") or {}, p.get("summonerSpells") or {}
        if not isinstance(sp, dict):sp = {}
        cid = data.champ_id(p.get("rawChampionName", ""), p.get("championName", ""))
        its = []
        for item in sorted(p.get("items") or [], key=lambda i: int(i.get("slot", 0) or 0)):
            iid = str(item.get("itemID") or "")
            name = item.get("displayName") or data.items.get(iid, {}).get("n")
            if name:
                its.append({"id":iid, "n":name, "slot":int(item.get("slot", 0) or 0), "count":int(item.get("count", 1) or 1)})
        return {
            "champ": p.get("championName", "?"), "id": cid, "is_me": p is mine, "form": p.get("_temporary_form",""), "level": int(p.get("level", 1) or 1),
            "k": int(sc.get("kills", 0) or 0), "d": int(sc.get("deaths", 0) or 0), "a": int(sc.get("assists", 0) or 0),
            "cs": int(sc.get("creepScore", 0) or 0),
            "spells": [summoner_name(sp.get(x)) for x in ("summonerSpellOne", "summonerSpellTwo")],
            "dead": int(round(_f(p.get("respawnTimer")))) or 1 if p.get("isDead") else 0, "items": its,
        }

    # 同名未消歧、阵营尚未返回时，不能把双方全部列成敌人。
    allies = [pack(p) for p in players if p.get("team") == team] if team else []
    enemies = [pack(p) for p in players if p.get("team") and p.get("team") != team] if team else []
    me = next((p for p in allies if p["is_me"]), {"champ": "未知", "id": "", "level": 1, "k": 0, "d": 0, "a": 0, "spells": [], "dead": 0, "items": [], "cs": 0, "is_me": True})
    crit = _f(stats.get("critChance"))
    t = _f(gd.get("gameTime"))
    levels = {s: int(_f((ab.get(s) or {}).get("abilityLevel"))) for s in SLOTS}
    names={}
    for p in players:
        full=_pname(p)
        value=(data.champs.get(data.champ_id(p.get("rawChampionName",""),p.get("championName","")),{}).get("n") or p.get("championName","?"),p.get("team")==team,p is mine)
        for label in {full,full.split("#")[0],p.get("summonerName")}:
            if label:names[label]=None if label in names else value
    def who(n):
        label=str(n or "")
        if label in names:return names[label]
        if "#" in label and not any(k.startswith(label.split("#")[0]+"#") for k in names):
            return names.get(label.split("#")[0])
        return None
    events = []
    for e in ((raw.get("events") or {}).get("Events") or []):
        events.append({"id": int(_f(e.get("EventID"))), "name": e.get("EventName", ""), "t": _f(e.get("EventTime")),
                       "killer": who(e.get("KillerName")), "victim": who(e.get("VictimName")),
                       "assist": [who(a) for a in (e.get("Assisters") or []) if who(a)], "raw_killer": "",
                       "result": e.get("Result", "")})
    mode = str(gd.get("gameMode") or "UNKNOWN").upper()
    ak, ek = sum(p["k"] for p in allies), sum(p["k"] for p in enemies)
    return {
        "in_game": True, "t": t, "clock": "%02d:%02d" % divmod(int(t), 60), "mode": mode, "mode_cn": MODE_CN.get(mode, mode), "aram": mode in ARAM_LIKE,
        "me": {**me, "gold": int(_f(act.get("currentGold"))), "level": int(act.get("level") or me["level"]), "levels": levels,
               "unspent": max(0, int(act.get("level") or me["level"]) - sum(levels.values())) if any(levels.values()) or me["level"] else 0},
        "stats": {"ad": round(_f(stats.get("attackDamage"))), "ap": round(_f(stats.get("abilityPower"))), "crit": round(crit * 100 if 0 < crit <= 1 else crit),
                  "haste": round(_f(stats.get("abilityHaste"))), "armor": round(_f(stats.get("armor"))), "mr": round(_f(stats.get("magicResist"))),
                  "hp": round(_f(stats.get("currentHealth"))), "max_hp": round(_f(stats.get("maxHealth"))),
                  "mp": round(_f(stats.get("resourceValue"))), "max_mp": round(_f(stats.get("resourceMax"))), "as": round(_f(stats.get("attackSpeed")), 2)},
        "allies": allies, "enemies": enemies, "score": [ak, ek], "events": events,
        "alt_items": any(i["id"].startswith("77") and len(i["id"]) == 6 for p in allies + enemies for i in p["items"]),
        "sig": "game-" + (game_number(gd) or mode),
    }


def next_skill(state: Dict[str, Any], prio: List[str]) -> str:
    """按加点顺序给出现在能点的那个技能（官方 QWER 槽位）。"""
    lv, sk = state["me"]["level"], dict(state["me"]["levels"])
    if state["me"]["id"] in ODD_SKILLS:
        return ""
    if sk["R"] < (3 if lv >= 16 else 2 if lv >= 11 else 1 if lv >= 6 else 0):
        return "R"
    order = [s for s in prio if s in ("Q", "W", "E")] + [s for s in ("Q", "W", "E") if s not in prio]
    if lv >= 3:
        for s in order:
            if sk[s] == 0:
                return s
    for s in order:
        if sk[s] < min(5, (lv + 1) // 2):
            return s
    return ""


# ---------------------------------------------------------------- 装备
BUILDS = {
    "mage": ["卢登的回声", "法师之靴", "影焰", "灭世者的死亡之帽", "虚空之杖", "中娅沙漏"],
    "marksman": ["收集者", "狂战士胫甲", "无尽之刃", "疾射火炮", "多米尼克领主的致意", "饮血剑"],
    "onhit": ["破败王者之刃", "狂战士胫甲", "鬼索的狂暴之刃", "智慧末刃", "界弓", "幻影之舞"],
    "assassin": ["幽梦之灵", "明朗之靴", "收集者", "赛瑞尔达的怨恨", "夜之锋刃", "死亡之舞"],
    "fighter": ["三相之力", "铁板靴", "黑色切割者", "斯特拉克的挑战护手", "死亡之舞", "玛莫提乌斯之噬"],
    "apfighter": ["裂隙制造者", "法师之靴", "兰德里的折磨", "中娅沙漏", "瑞莱的冰晶节杖", "灭世者的死亡之帽"],
    "crit": ["破败王者之刃", "狂战士胫甲", "无尽之刃", "不朽盾弓", "死亡之舞", "幻影之舞"],
    "tank": ["心之钢", "铁板靴", "日炎圣盾", "振奋盔甲", "荆棘之甲", "兰顿之兆"],
    "enchanter": ["月石再生器", "明朗之靴", "炽热香炉", "流水法杖", "救赎", "米凯尔的祝福"],
}
KIND = {"Qiyana": "assassin", "Pyke": "assassin", "Senna": "marksman", "Thresh": "tank", "Rakan": "tank", "Gnar": "tank", "Nilah": "crit", "Yasuo": "crit",
        "Yone": "crit", "Tryndamere": "crit", "Gangplank": "crit", "Viego": "crit", "Kayle": "onhit", "Bard": "tank"}
ONHIT = {"Kaisa", "Kalista", "KogMaw", "Varus", "Vayne", "Belveth", "Irelia", "Kindred", "MasterYi"}
ENCHANTERS = {"Janna", "Karma", "Lulu", "Milio", "Nami", "Seraphine", "Sona", "Soraka", "Yuumi", "Ivern", "Renata", "Taric"}


def build_kind(data: Data, cid: str) -> str:
    c = data.champs.get(cid)
    if not c:
        return "mage"
    if cid in KIND:
        return KIND[cid]
    if cid in ENCHANTERS:
        return "enchanter"
    if cid in ONHIT:
        return "onhit"
    if cid in AP_FIGHTER:
        return "apfighter"
    tag = (c["tags"] or ["Mage"])[0]
    if tag == "Marksman":
        return "marksman"
    if tag == "Tank":
        return "tank"
    if tag == "Fighter":
        return "apfighter" if c["mag"] > c["atk"] + 1 else "fighter"
    if tag == "Assassin":
        return "mage" if c["mag"] > c["atk"] else "assassin"
    if tag == "Support" and c["mag"] < 5:
        return "tank"
    return "mage"


def default_build(data: Data, state: Dict[str, Any], common: Optional[List[List[str]]] = None) -> List[str]:
    """没有 AI 建议时的出装。大乱斗先用统计里最常见的好路线，再补靴子和同类英雄的后续装备。"""
    kind = build_kind(data, state["me"]["id"])
    plan = list(BUILDS[kind])
    if common and state["aram"]:
        core = [data.items[i]["n"] for i in common[0] if i in data.items]
        if len(core) >= 2:
            boots = [x for x in plan if "Boots" in data.items[data.find_item(x)]["tags"]]
            plan = core[:1] + boots + core[1:] + [x for x in plan if x not in core and x not in boots]
            plan = plan[:6]
    heal = sum(1 for p in state["enemies"] if p["id"] in HEALERS)
    if heal >= 2:
        anti = {"mage": "莫雷洛秘典", "apfighter": "莫雷洛秘典", "marksman": "凡性的提醒", "crit": "凡性的提醒", "assassin": "凡性的提醒", "fighter": "炼金朋克链锯剑", "tank": "荆棘之甲"}.get(kind)
        if anti:
            plan = [x for x in plan if x != anti]
            plan.insert(3, anti)
            plan = plan[:6]
    return plan


def remaining_cost(data: Data, iid: str, owned: List[str]) -> Tuple[int, List[str]]:
    """扣掉身上已有的小件，还差多少钱；同时返回会用掉哪些小件。"""
    bag = Counter(owned)
    used: List[str] = []

    def walk(i: str, top: bool) -> int:
        it = data.items.get(i)
        if not it:
            return 0
        if not top and bag[i] > 0:
            bag[i] -= 1
            used.append(i)
            return 0
        parts = [p for p in it["f"] if p in data.items]
        if not parts:
            return it["t"]
        return it["b"] + sum(walk(p, False) for p in parts)

    return walk(iid, True), used


def shopping(data: Data, state: Dict[str, Any], wanted: List[str]) -> Dict[str, Any]:
    """按想买的顺序算：现在能买什么、下一件差多少、买不起整件时先买哪个小件。"""
    gold, owned = state["me"]["gold"], [str(i["id"]) for i in state["me"]["items"]]
    big = [i for i in owned if data.items.get(i, {}).get("t", 0) >= 2000 or "Boots" in data.items.get(i, {}).get("tags", ())]
    rows, left = [], gold
    for iid in pending_ids(data, state, wanted):
        it = data.items[iid]
        need, used = remaining_cost(data, iid, owned)
        row = {"id": iid, "name": it["n"], "total": it["t"], "need": need, "ok": need <= left, "lack": max(0, need - left), "desc": it["d"], "parts": [data.items[u]["n"] for u in used]}
        if row["ok"]:
            left -= need
            for u in used:
                owned.remove(u)
        rows.append(row)
    first = next((r for r in rows if not r["ok"]), None)
    if first:
        opts = []
        for p in data.items[first["id"]]["f"]:
            if p in data.items and p not in owned:
                c, _ = remaining_cost(data, p, owned)
                if 0 < c <= left:
                    opts.append((c, data.items[p]["n"]))
        if opts:
            c, n = max(opts)
            first["part_now"] = {"name": n, "cost": c}
    # 手上的钱这一趟具体买什么：买得起的整件，再加下一件的小件。小件按大的先买，买不起就往下拆。
    plan, purse, bag = [], gold, [str(i["id"]) for i in state["me"]["items"]]
    room = 6 - sum(1 for i in state["me"]["items"] if i["slot"] < 6 and i["n"])

    def take(iid: str, goal: str) -> bool:
        nonlocal purse, room
        cost, used = remaining_cost(data, iid, bag)
        if cost <= 0 or cost > purse or room + len(used) < 1:
            return False
        for u in used:
            bag.remove(u)
        bag.append(iid)
        purse, room = purse - cost, room + len(used) - 1
        plan.append({"id": iid, "name": data.items[iid]["n"], "cost": cost, "goal": goal})
        return True

    def pieces(iid: str, goal: str, have: Counter) -> None:
        for p in sorted((p for p in data.items[iid]["f"] if p in data.items), key=lambda p: -data.items[p]["t"]):
            if have[p] > 0:
                have[p] -= 1
            elif not take(p, goal):
                pieces(p, goal, have)

    for r in rows:
        if r["ok"]:
            take(r["id"], "")
    if first:
        pieces(first["id"], first["name"], Counter(bag))
    lack = max(0, remaining_cost(data, first["id"], bag)[0] - purse) if first else 0
    trip = {"buy": plan, "left": purse, "goal": first["name"] if first else "", "goal_id": first["id"] if first else "", "lack": lack}
    buy_now = [r["name"] for r in rows if r["ok"]]
    # 第七格是饰品/零食位，不占装备格
    slots_used = sum(1 for i in state["me"]["items"] if i["slot"] < 6 and i["n"])
    return {"gold": gold, "rows": rows, "buy_now": buy_now, "next": first, "trip": trip, "slots": min(6, slots_used), "big_count": len(big)}


# ---------------------------------------------------------------- 局面变化
class Tracker:
    """逐秒看局面，记下阵亡、花钱、比分走势，并在值得提醒的那一刻报出来。"""

    def __init__(self) -> None:
        self.reset(None)

    def reset(self, state: Optional[Dict[str, Any]]) -> None:
        self.sig = state["sig"] if state else ""
        self.start_t = state["t"] if state else 0.0
        self.last: Optional[Dict[str, Any]] = None
        self.hp: deque = deque(maxlen=8)
        self.score_hist: deque = deque(maxlen=200)
        self.deaths: List[Dict[str, Any]] = []
        self.kills: List[float] = []
        self.buys: List[Dict[str, Any]] = []
        self.max_gold = 0
        self.gold_sum, self.gold_n = 0, 0
        self.seen_events: set = set(e["id"] for e in (state or {}).get("events", []) if e["t"] < (state or {}).get("t", 0) - 5)
        self.aug_done: set = set(l for l in AUGMENT_LEVELS if state and state["me"]["level"] > l)
        self.unspent_since: Optional[float] = None
        self.unspent_said = 0.0
        self.gold_told: Dict[str, float] = {}
        self.enemy_items: set = set((p["champ"], i["n"]) for p in (state or {}).get("enemies", []) for i in p["items"])
        self.obj_said: set = set()
        self.last_kill_t = -99.0
        self.result = ""
        self.alive_since = self.start_t
        self._death_info = None

    def begins_match(self, s: Dict[str, Any]) -> bool:
        return not self.sig or s["sig"] != self.sig

    def feed(self, s: Dict[str, Any], data: Data, want: List[str], skill_prio: List[str]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        new = self.begins_match(s)
        if new:
            self.reset(s)
            out.append({"kind": "start"})
        t, me, prev = s["t"], s["me"], self.last
        st = s["stats"]
        self.hp.append((t, st["hp"] / st["max_hp"] if st["max_hp"] else 1.0))
        self.score_hist.append((t, s["score"][0], s["score"][1]))
        self.max_gold = max(self.max_gold, me["gold"])
        self.gold_sum += me["gold"]
        self.gold_n += 1

        for e in s["events"]:
            if e["id"] in self.seen_events:
                continue
            self.seen_events.add(e["id"])
            if e["name"] == "ChampionKill":
                self.last_kill_t = max(self.last_kill_t, e["t"])
                if e["killer"] and e["killer"][2]:
                    self.kills.append(e["t"])
                if e["victim"] and e["victim"][2]:
                    who = [e["killer"][0]] if e["killer"] else [{"Turret": "防御塔", "Minion": "小兵"}.get(re.split(r"_|\d", e["raw_killer"])[0], "")]
                    who += [a[0] for a in e["assist"]]
                    self._death_info = {"by": [w for w in who if w], "t": e["t"]}
            elif e["name"] == "GameEnd":
                self.result = str(e["result"] or "")
                out.append({"kind": "end", "result": self.result})

        died = me["dead"] > 0 and (prev is None or prev["me"]["dead"] == 0)
        if died:
            info = getattr(self, "_death_info", None) or {}
            fresh = info if info and abs(t - info.get("t", -99)) < 12 else {}
            hp_before = max((h for x, h in self.hp if 0 < t - x <= 8), default=None)
            self.deaths.append({"t": t, "clock": s["clock"], "by": fresh.get("by", []), "gold": me["gold"], "level": me["level"],
                                "alive": max(0, t - self.alive_since), "hp_before": None if hp_before is None else round(hp_before, 2), "respawn": me["dead"]})
            out.append({"kind": "death"})
        if prev is not None and prev["me"]["dead"] > 0 and me["dead"] == 0:
            self.alive_since = t
            out.append({"kind": "respawn"})

        if prev is not None:
            a, b = Counter(i["n"] for i in prev["me"]["items"]), Counter(i["n"] for i in me["items"])
            for n in (b - a):
                if n in data.upgrades:
                    continue  # 叠满后自动变身，不是又花钱买了一件
                self.buys.append({"t": t, "clock": s["clock"], "name": n})
                out.append({"kind": "bought", "item": n})

        if s["mode"] == "KIWI":
            for l in AUGMENT_LEVELS:
                if me["level"] >= l and l not in self.aug_done:
                    self.aug_done.add(l)
                    out.append({"kind": "augment", "level": l})

        nxt = next_skill(s, skill_prio) if me["unspent"] > 0 and me["level"] <= 18 else ""
        if nxt:
            if self.unspent_since is None:
                self.unspent_since = t
            if t - self.unspent_since >= 10 and t - self.unspent_said >= 45 and not self.in_fight(t):
                self.unspent_said = t
                out.append({"kind": "skill_point", "slot": nxt, "n": me["unspent"]})
        else:
            self.unspent_since = None

        if not died and me["dead"] == 0 and want and t > 60:
            shop = shopping(data, s, want)
            if shop["buy_now"] and shop["slots"] <= 6:
                n = shop["buy_now"][0]
                big = next((r for r in shop["rows"] if r["name"] == n), {})
                if big.get("total", 0) >= 2000 and t - self.gold_told.get(n, -999) >= 240 and t - self.alive_since >= 20:
                    self.gold_told[n] = t
                    out.append({"kind": "can_buy", "item": n})

        for p in s["enemies"]:
            for i in p["items"]:
                key = (p["champ"], i["n"])
                if key not in self.enemy_items:
                    self.enemy_items.add(key)
                    if (data.items.get(i["id"]) or {}).get("t", 0) >= 2000:
                        out.append({"kind": "enemy_item", "champ": p["champ"], "item": i["n"], "id": i["id"]})

        if s["mode"] in ("CLASSIC", "SWIFTPLAY"):
            for tag, at, words in (("dragon", 255, "第一条小龙"), ("baron", 1155, "大龙")):
                if tag not in self.obj_said and at <= t <= at + 12:
                    self.obj_said.add(tag)
                    out.append({"kind": "objective", "name": words})
        self.last = s
        return out

    def in_fight(self, t: float) -> bool:
        if t - self.last_kill_t <= 5:
            return True
        recent = [h for x, h in self.hp if t - x <= 4]
        return bool(recent) and max(recent) - recent[-1] >= 0.12

    def trend(self, t: float, span: float = 90) -> Tuple[int, int]:
        old = next(((a, b) for x, a, b in self.score_hist if x >= t - span), None)
        if not old or not self.score_hist:
            return 0, 0
        return self.score_hist[-1][1] - old[0], self.score_hist[-1][2] - old[1]

    def report(self) -> Dict[str, Any]:
        """整局的事实，给复盘和日志用。"""
        s = self.last
        if not s:
            return {}
        me, (ak, ek) = s["me"], s["score"]
        by = Counter(x for d in self.deaths for x in d["by"][:1])
        return {
            "champ": me["champ"], "id": me["id"], "mode": s["mode"], "mode_cn": s["mode_cn"], "clock": s["clock"], "minutes": round(s["t"] / 60, 1),
            "result": {"Win": "胜", "Lose": "负"}.get(self.result, ""), "score": f"{ak}:{ek}", "kda": f"{me['k']}/{me['d']}/{me['a']}",
            "kp": round(100 * (me["k"] + me["a"]) / ak) if ak else 0, "items": [i["n"] for i in me["items"]], "gold_left": me["gold"],
            "max_gold": self.max_gold, "avg_gold": round(self.gold_sum / self.gold_n) if self.gold_n else 0,
            "deaths": self.deaths[-14:], "killed_by": by.most_common(3), "rich_deaths": sum(1 for d in self.deaths if d["gold"] >= 3000),
            "short_lives": sum(1 for d in self.deaths if d["alive"] <= 25), "buys": self.buys[-20:],
            "enemies": [{"champ": p["champ"], "kda": f"{p['k']}/{p['d']}/{p['a']}", "items": [i["n"] for i in p["items"]]} for p in s["enemies"]],
        }


# ---------------------------------------------------------------- 说话
FREQ = {"少": {"gap1": 45, "gap2": 12, "topic": 240}, "标准": {"gap1": 18, "gap2": 4, "topic": 150}, "多": {"gap1": 7, "gap2": 0, "topic": 80}}
TOPICS = (
    ("gold", r"金币|块钱|巨款|大件|攒钱|花钱|买得起|存款|兜里|口袋"), ("skill", r"技能点|加点|没点"), ("augment", r"强化|三选一|刷新"),
    ("anti_heal", r"重伤|回血|回复"), ("position", r"站位|后排|前排|走位|靠后"),
)


def topic_of(text: str) -> str:
    return next((n for n, p in TOPICS if re.search(p, text)), "")


def clean_line(text: str) -> Tuple[str, str]:
    """只摘掉认识的语气标记，保留【左边】等正文。"""
    s = re.sub(r"[#*\x60>|]+", "", str(text or ""))
    s = re.sub(r"^[\s\-•]+", "", s)
    s, mood = split_tag(s)
    s = s.replace("_", "").strip().replace("\n", "，")
    return re.sub(r"\s+", " ", s).strip(), mood


DANGER = re.compile(r"血|退|撤|跑|躲|死|危险|小心|别")


def say_form(text: str) -> str:
    """只改念出来的字，屏幕上不变。“闭眼选”合成后容易听成别的字。"""
    return re.sub(r"闭着?眼睛?(?:就|都)?(?=[选拿点冲买挑抢])", "直接", text)


def tone(text: str, topic: str, mood: str) -> str:
    """加点、花钱这种小事不用着急的语气；话里带着危险时照旧。"""
    return "calm" if mood == "urgent" and topic in ("skill", "gold") and not DANGER.search(text) else mood


HANG = re.compile(r"(要是|如果|虽然|尽管|但是?|不过|而且|因为|所以|等到?|趁着?|然后|再|除非|只要|当|一旦|若)")


def shorten(text: str, limit: int) -> str:
    """只在一句话说完的地方收尾。第一句本身就长时，多说几个字也把它说完。"""
    if len(text) <= limit:
        return text
    ends = [m.end() for m in re.finditer("[。！？!?~～；;]+", text)]
    fit = [e for e in ends if e <= limit]
    if fit and fit[-1] >= min(10, limit // 3):
        return re.sub(r"[；;]+$", "。", text[:fit[-1]])
    one = next((e for e in ends if e >= 10), len(text))
    if one <= limit + 26:
        return re.sub(r"[；;]+$", "。", text[:one])
    parts = [p for p in re.split(r"(?<=[，,、])", text[:one])]
    keep = ""
    for p in parts:  # 实在太长才在逗号处断
        if keep and len(keep) + len(p) > limit + 10:
            break
        keep += p
    while True:  # 断在“要是”“但”这种半句上就再往前退一格
        cut = max(keep.rstrip("，,、").rfind("，"), keep.rstrip("，,、").rfind(","))
        if cut >= 8 and HANG.match(keep[cut + 1:]):
            keep = keep[:cut + 1]
        else:
            break
    return re.sub(r"[；;，,、]*$", "。", keep[:limit * 2])


def similar(a: str, b: str) -> float:
    n = lambda s: re.sub(r"[^\w\u4e00-\u9fff]|喵|呀|啦|哦|吧|呢", "", s)
    g = lambda s: Counter(s[i:i + 2] for i in range(len(s) - 1))
    x, y = g(n(a)), g(n(b))
    total = min(sum(x.values()), sum(y.values()))
    return sum((x & y).values()) / total if total else 0.0


class SpeechGate:
    """每句话开口前过一遍：重复、话题刚说过、太密、过期就不说，并记下原因。打团时照说，只是更短。"""

    def __init__(self, freq: str = "标准"):
        self.freq = freq
        self.recent: deque = deque(maxlen=10)  # (时间, 话, 话题)
        self.last_end = -999.0

    def check(self, text: str, prio: int, now: float, fight: bool = False, topic: str = "", limit: int = 60) -> Dict[str, Any]:
        line, mood = clean_line(text)
        if len(line) < 3:
            return {"ok": False, "reason": "教练判断现在不用说", "text": "", "mood": mood, "topic": topic}
        topic = topic or topic_of(line)
        cfg = FREQ.get(self.freq, FREQ["标准"])
        cap = limit if prio >= 3 else (min(limit, 34) if fight else limit)
        line = shorten(line, cap)
        res = {"ok": True, "reason": "", "text": line, "mood": mood, "topic": topic, "fight": fight}
        for ts, old, _ in self.recent:
            sim = similar(line, old)
            if now - ts < (25 if prio >= 3 else 300) and sim >= (0.95 if prio >= 3 else 0.55):
                return {**res, "ok": False, "reason": f"{int(now - ts)} 秒前说过差不多的话（相似 {sim:.0%}）"}
        if prio <= 1 and topic:
            for ts, old, tp in self.recent:
                if tp == topic and now - ts < cfg["topic"]:
                    return {**res, "ok": False, "reason": f"“{ {'gold': '花钱', 'skill': '加点', 'augment': '强化', 'anti_heal': '重伤', 'position': '站位'}.get(topic, topic) }”这个话题 {int(now - ts)} 秒前刚说过"}
        gap = {1: cfg["gap1"], 2: cfg["gap2"]}.get(prio, 0)
        if now - self.last_end < gap:
            return {**res, "ok": False, "wait": gap - (now - self.last_end), "reason": f"离上一句只有 {now - self.last_end:.0f} 秒，太密"}
        return res

    def spoken(self, text: str, topic: str, now: float) -> None:
        self.recent.append((now, text, topic))
        self.last_end = now

    def lines(self, n: int = 4) -> List[str]:
        return [x[1] for x in list(self.recent)[-n:]]


PERSONA = {
    'claude': '先交代站位与风险，再给一个简短理由。',
    'gpt': '先给一个可执行的动作。信息不全就指出还缺什么。',
    'grok': '措辞干脆，抓住转瞬即逝的窗口，不用嘲讽。',
    'gemini': '用短句和日常用语，一次只讲一个决定。',
    'deepseek': '按时间解释前因后果，区分观察和推断。',
    'qwen': '优先讲最容易做到的下一步，少用术语。',
    'kimi': '语气轻快，先提醒安全位置，再说明反打条件。',
}
LINES = {
    "can_buy": ["钱够{item}了，下次阵亡先把它买了。", "{item}的钱攒够啦，打完这波可以换装备。", "{item}已经买得起，记得花掉。"],
    "death_buy": ["这次能直接买{item}。", "复活前把{item}买好。", "{item}够钱了，先买它。"],
    "skill_point": ["有技能点没加，点{key}键。", "升级了，先把{key}键点上。", "{key}键可以加点了。"],
    "augment": ["到{level}级了，下次阵亡能选强化，牌出来按F7。", "{level}级强化有了，看到三张牌就按F7。"],
    "augment_dir": ["到{level}级了，下次阵亡能选强化，方向是{dir}，牌出来按F7。", "{level}级强化有了，方向是{dir}，看到三张牌就按F7。"],
    "objective": ["{name}还有四十五秒，先清线再过去。"],
}




class Phrases:
    """本地短句轮着用，同一件事不会每次同一句。"""

    def __init__(self) -> None:
        self.i: Counter = Counter()

    def get(self, kind: str, char: str = "", **kw: Any) -> str:
        opts = LINES[kind]
        s = opts[self.i[kind] % len(opts)].format(**kw)
        self.i[kind] += 1
        return s


# ---------------------------------------------------------------- 发给 Gemini 的内容
def _items_str(p: Dict[str, Any], data: Data, big_only: bool = False) -> str:
    names = []
    for i in p["items"]:
        price = (data.items.get(i["id"]) or {}).get("t", 0)
        if big_only and price < 2000:
            continue
        names.append(i["n"])
    return "、".join(names) or "无大件" if big_only else "、".join(names) or "无"


def team_read(data: Data, team: List[Dict[str, Any]]) -> Dict[str, Any]:
    """从计分板装备和英雄定位算出：谁打物理、谁打魔法、谁肉、谁能回血。"""
    phys, magic, tank, heal, armor, mr = [], [], [], [], 0, 0
    for p in team:
        c = data.champs.get(p["id"]) or {}
        ad = ap = hp = ar = m = 0.0
        for i in p["items"]:
            st = (data.items.get(i["id"]) or {}).get("st") or {}
            ad += _f(st.get("FlatPhysicalDamageMod"))
            ap += _f(st.get("FlatMagicDamageMod"))
            hp += _f(st.get("FlatHPPoolMod"))
            ar += _f(st.get("FlatArmorMod"))
            m += _f(st.get("FlatSpellBlockMod"))
        armor += ar
        mr += m
        is_ap = ap > ad if ap or ad else c.get("mag", 5) > c.get("atk", 5)
        (magic if is_ap else phys).append(p["champ"])
        if hp >= 900 or ar + m >= 130 or ("Tank" in (c.get("tags") or []) and ad + ap < 80):
            tank.append(p["champ"])
        if p["id"] in HEALERS:
            heal.append(p["champ"])
    return {"phys": phys, "magic": magic, "tank": tank, "heal": heal, "armor": round(armor), "mr": round(mr)}


def facts(state: Dict[str, Any], tr: Tracker, data: Data, keys: Dict[str, str], shop: Dict[str, Any], brief: bool = False, *, enemy_skills: bool = True) -> str:
    """本地算好的准确局面。AI 直接用，不必再从截图里认。"""
    s, me, st = state, state["me"], state["stats"]
    c = data.champs.get(me["id"]) or {"s": []}
    da, db = tr.trend(s["t"])
    lead = s["score"][0] - s["score"][1]
    L = [f"局面：{s['mode_cn']} {s['clock']}，人头 我方{s['score'][0]}:{s['score'][1]}敌方（{'领先' if lead > 0 else '落后' if lead < 0 else '持平'}{abs(lead) or ''}），最近90秒 我方+{da} 敌方+{db}"]
    if any(p.get("form") for p in s["allies"] + s["enemies"]):
        L.append("佛耶戈正在附身。名单和装备保留本体最近一次资料，当前形态的技能、属性和装备可能不同，勿按本体面板判断临时技能。")
    sk = " ".join(f"{keys[x]}({(c['s'][i]['n'] if i < len(c['s']) else '')})Lv{me['levels'][x]}" for i, x in enumerate(SLOTS))
    kp = round(100 * (me["k"] + me["a"]) / s["score"][0]) if s["score"][0] else 0
    L.append(f"我：{me['champ']} Lv{me['level']}，{me['k']}/{me['d']}/{me['a']}，参团{kp}%，生命{round(100 * st['hp'] / st['max_hp']) if st['max_hp'] else 0}%，{'阵亡，' + str(me['dead']) + '秒后复活' if me['dead'] else '存活'}")
    L.append(f"技能：{sk}" + (f"，有{me['unspent']}个技能点没加" if me["unspent"] and me["id"] not in ODD_SKILLS and me["level"] <= 18 else ""))
    if not brief:
        L.append(f"面板：攻击{st['ad']} 法强{st['ap']} 暴击{st['crit']}% 急速{st['haste']} 护甲{st['armor']} 魔抗{st['mr']} 最大生命{st['max_hp']}")
        sp = [x for x in me["spells"] if x]
        if sp:
            L.append("召唤师技能：" + "，".join(f"{keys.get(k, k)}键={n}" for k, n in zip(("S1", "S2"), me["spells"]) if n))
    L.append(f"我的装备（{shop['slots']}/6格）：{_items_str(me, data)}；身上金币 {me['gold']}")
    hint = route_hint(data, state)
    if hint:
        L.append(hint)
    if shop["rows"]:
        L.append("本地算好的价格（按这个顺序一件件买，后面的差额已扣掉前面花的钱）：" + "；".join(f"{r['name']}{'现在买得起' if r['ok'] else '还差' + str(r['lack'])}（补差价{r['need']}）" for r in shop["rows"][:3]))
    if tr.deaths:
        d = tr.deaths[-1]
        if me["dead"]:
            L.append(f"这次阵亡：{d['clock']}，被{'、'.join(d['by'][:5]) or '未知'}击杀（{len(d['by'])}人参与）{'' if d['hp_before'] is None else '，死前8秒血量%d%%' % (d['hp_before'] * 100)}，这条命活了{d['alive']:.0f}秒")
        if not brief and len(tr.deaths) > 1:
            L.append("之前几次阵亡：" + "；".join(f"{x['clock']} 被{(x['by'] or ['未知'])[0]}等{len(x['by'])}人，活了{x['alive']:.0f}秒" for x in tr.deaths[-5:-1]))
    r = team_read(data, s["enemies"])
    L.append(f"敌方构成：物理输出 {'、'.join(r['phys']) or '无'}；魔法输出 {'、'.join(r['magic']) or '无'}；很肉 {'、'.join(r['tank']) or '无'}；能回血 {'、'.join(r['heal']) or '无'}；装备共加护甲{r['armor']}、魔抗{r['mr']}")
    row = lambda p, big: f"- {p['champ']} Lv{p['level']} {'阵亡' + str(p['dead']) + '秒' if p['dead'] else '存活'}，{_items_str(p, data, big)}"
    def enemy_row(p: Dict[str, Any]) -> str:
        line = row(p, brief)
        if not enemy_skills:
            return line
        spells = list(p.get("spells") or [])[:2]
        slots = "、".join(n or "未知" for n in (spells + ["", ""])[:2])
        ultimate = ultimate_name(data, p.get("id", "")) or "未知"
        return f"{line}，携带召唤师技能 {slots}，英雄大招 {ultimate}"

    L.append("敌方：\n" + "\n".join(enemy_row(p) for p in s["enemies"]))
    if enemy_skills and s["enemies"]:
        L.append("以上敌方技能仅为携带信息和技能名称。学习、施放和冷却状态未知，不推断能否使用。")
    if not brief:
        L.append("队友：\n" + "\n".join(row(p, True) for p in s["allies"] if not p["is_me"]))
    return "\n".join(L)


MODE_RULES = {
    "KIWI": "模式规则（海克斯大乱斗）：不能回城，只有阵亡后或还没离开泉水时才能买装备和选强化；开局、7级、11级、15级附近能选强化，三张或四张里选一张，每张可以重摇一次；没有野区、小龙和大龙。不要叫玩家回城、打龙或去野区。",
    "ARAM": "模式规则（极地大乱斗）：不能回城，只有阵亡后才能买装备；没有野区、小龙和大龙。不要叫玩家回城、打龙或去野区。",
}


def skill_table(data: Data, cid: str, keys: Dict[str, str]) -> str:
    c = data.champs.get(cid)
    if not c:
        return ""
    return "\n".join([f"被动 {c['pn']}：{c['pd'][:80]}"] + [f"{keys[x]}键 = {s['n']}（官方{x}）：{s['d'][:90]}" for x, s in zip(SLOTS, c["s"])])


ASK = {
    "opening": ("新的一局刚开始。教玩家这局怎么打。",
                ["voice", "now", "why", "buy_next", "buy_why", "skill_prio", "threats", "drill"]),
    "death": ("玩家刚阵亡，正在看商店。说清这次为什么死、下一条命改哪一点；装备按局势给出后面几件。",
              ["voice", "now", "lesson", "buy_next", "buy_why", "threats", "drill"]),
    "augment": ("截图里是强化选牌，一排三张或四张。认出每一张牌，按这局的英雄、装备和对手排序，说明每张好在哪、什么时候不选。",
                ["voice", "ranking", "not_best", "reroll"]),
    "ask": ("玩家按键提问：现在怎么打？给两个可行的选择，说明各自适合什么情况，再说你更倾向哪个。",
            ["voice", "now", "choices", "why", "buy_next", "buy_why", "threats", "lesson"]),
    "patrol": ("例行更新副屏。voice 优先讲对手：谁变强了、现在防谁的哪一招、怎么躲，或者他们少了谁可以怎么打。玩家自己看得见的事不要说，例如“你残血了往后退”“有技能点没加”“钱够了”。没有新的、有用的事要说时，voice 留空字符串，不要硬找话说。",
               ["voice", "now", "why", "threats", "buy_next"]),
}
FIELD = {
    "voice": '"voice": "[情绪] 像队友在耳边说话，先给结论，用自然的停顿带一句理由。通常20至40字，紧急提醒更短"',
    "now": '"now": "副屏大字，接下来最该做的一件事，25字内"',
    "why": '"why": "给新手讲清原理，80到160字，可以分2到3点"',
    "lesson": '"lesson": "这次阵亡或失误的原因和改法，60字内"',
    "choices": '"choices": [{"do": "做法", "when": "什么情况下选它"}, {"do": "", "when": ""}]',
    "buy_next": '"buy_next": ["接下来要买的装备官方中文全名，按顺序3到5件，不含已有的"]',
    "buy_why": '"buy_why": "为什么是这个顺序，针对对面谁，60字内"',
    "skill_prio": '"skill_prio": ["{Q}", "{W}", "{E}"]',
    "threats": '"threats": [{"who": "敌方英雄名，最多3个，最该防的放第一", "why": "他现在强在哪、哪一招最要命、怎么躲，40字内"}]',
    "drill": '"drill": "下一条命只练的一个小动作，25字内"',
    "ranking": '"ranking": [{"name": "牌面官方名字", "grade": "首选/可以/别选", "why": "40字内"}, {}, {}，四张牌时再加一个 {}]',
    "not_best": '"not_best": "首选不是数据最好的那张时，写这局为什么不拿数据最好的，要点名那张牌，50字内；一致就留空"',
    "reroll": '"reroll": "哪张值得重摇，不用就写不用"',
    "aug_plan": '"aug_plan": {"dir": "这局强化该往什么方向拿，例如“叠技能急速”，10字内", "why": "为什么，结合英雄、对面和已经拿到的强化，70字内", "want": ["最想要的强化官方名字，3到6个，三种颜色都要有"], "avoid": "哪一类别拿、为什么，30字内"}',
}


class PromptMaker:
    """每局第一次、每隔 10 次、或换了对话时发完整规则，其余只发简短提醒，事实数据每次都是全的。"""

    def __init__(self, data: Data):
        self.data = data
        self.sig = ""
        self.n = 0
        self.rules = ""

    def make(self, job_id: str, trigger: str, state: Optional[Dict[str, Any]], tr: Tracker, keys: Dict[str, str], shop: Dict[str, Any], *,
             char: str = "gemini", profile: str = "", note: str = "", lessons: Optional[List[str]] = None, said: Optional[List[str]] = None,
             unfamiliar: bool = False, aug_hint: str = "", refs: Optional[List[str]] = None, variant: str = "text", image: bool = False, local_said: str = "", foes: str = "", force_full: bool = False, split: bool = False, deep: str = "") -> str:
        """split 为真时规则另放在 self.rules，由常驻会话决定要不要发。"""
        head, fields = ASK[trigger]
        sig = (state or {}).get("sig", "none")
        full = split or force_full or sig != self.sig or self.n % 10 == 0
        self.n = 1 if sig != self.sig else self.n + 1
        self.sig = sig
        brief = variant == "brief" and trigger in ("death", "patrol")
        kiwi = bool(state) and state["mode"] == "KIWI" and trigger in ("opening", "augment", "ask")
        if kiwi:
            if trigger!="augment":
                fields = fields + ["aug_plan"]
            if trigger == "opening":
                head += "voice 最后带半句：这局强化往哪个方向拿。"
        schema = ",\n".join(FIELD[f] for f in fields)
        if trigger == "augment":
            schema = schema.replace(FIELD["voice"], '"voice": "[情绪] 选位置的完整牌名，跟一句口语化的原因。只说首选，尽量在28字内"')
        for x in ("Q", "W", "E"):
            schema = schema.replace("{%s}" % x, keys[x])
        P = [f"【{job_id}】{head}"]
        self.rules = ""
        if full:
            P.append("\n".join([
                "你是英雄联盟副屏教练，教一位刚学这个游戏、但操作水平很高的玩家（射击游戏顶尖）。",
                f"说话风格：{PERSONA.get(char, PERSONA['gemini'])}。称呼自然，换着开场，不要每次都用同样的感叹词。",
                "要求：",
                "1. 只输出一个 JSON，放在 ```text 代码块里。不要调用工具，不要写文件，不要解释。id 放第一，voice 放第二。",
                f"2. 技能只用玩家的键位：{keys['Q']}=1技能 {keys['W']}=2技能 {keys['E']}=3技能 {keys['R']}=大招，召唤师技能 {keys['S1']}/{keys['S2']}。不要写 QWER 官方键位。",
                "3. 下面的文字数据来自游戏官方接口，是准确的，以它为准，不用再从截图里认装备和数字。没给的信息就不要编。",
                "4. 说做法，也说原因。不要评价其他玩家。敌方技能只讲如何防范，不断言是否已放或就绪，不推算冷却。",
                "5. voice 不念数字表、不念出装清单，不说过时的瞬间画面。voice 开头的情绪从 " + "/".join(MOODS) + " 里选一个。",
            ]))
            if state and state["mode"] in MODE_RULES:
                P.append(MODE_RULES[state["mode"]])
            if state:
                tb = skill_table(self.data, state["me"]["id"], keys)
                if tb:
                    P.append("玩家的英雄技能：\n" + tb)
            if profile:
                P.append("玩家情况：" + profile[:160])
            if note:
                P.append("这个英雄的旧笔记：" + note[:240])
            if lessons:
                P.append("这个英雄最近的教训：" + "；".join(lessons[-3:])[:240])
            if unfamiliar:
                P.append("玩家对这个英雄不熟：多讲技能怎么用、怎么连、什么时候进场和撤退。")
        if split:
            self.rules, P = "\n\n".join(P[1:]), P[:1]
        if split or not full:
            P.append(f"规则同前：只输出 ```text 代码块里的一个 JSON，id 第一、voice 第二；键位用 {keys['Q']}/{keys['W']}/{keys['E']}/{keys['R']}；数据以下面文字为准。")
        P.append("voice 非空时用一个英文语气标签开头。建议要笃定，遇险才急，失误后先安慰，有好机会再兴奋。保留角色的口吻，别照着列表念。")
        if state:
            P.append("【官方数据】\n" + facts(state, tr, self.data, keys, shop, brief, enemy_skills=trigger!="augment"))
            if trigger in ("opening", "ask") and state["enemies"]:
                P.append("【重点威胁】只从敌方选最需防备的一人，优先提醒玩家怎么规避。"
                         "在 threats 里结合该英雄已知的召唤师技能和大招名，写清威胁与具体走位。"
                         "开局可说之后要防什么。技能未知则省略，不把队友当作对手，"
                         "不得断言敌人已施放、技能就绪或仍在冷却，不推算时间。")
        if foes and trigger != "augment":
            P.append("【对手】" + foes)
        if deep and trigger in ("ask", "death", "patrol"):
            P.append("【深度分析的结论】" + deep + "。副屏上已经有详细内容，这里只管眼前。出装顺序跟它一致，局势变了以现在为准。")
        if trigger=="augment":
            P.append("先说建议选哪张，带上完整牌名。合拍时用 [playful]、[proud]，特别惊喜才用 [excited]。ranking 必须按推荐度从高到低写全牌面上的每一张（三张就写三张，四张就写四张），第一张标为首选并与语音一致，其他的标为可以或别选。每张结合当前英雄、装备或敌人给出一句20字内的理由。牌的名字与位置只以本轮为准，无法确认时不要猜，把 ranking 留空。不要假定玩家会选择推荐项。")
        if refs:
            P.append("【参考】（大样本统计、平衡修正、玩家自己的历史，只表示倾向，以这局的实际情况为准）\n" + "\n".join("- " + x for x in refs))
        if aug_hint:
            P.append(("【强化数据】国服大量对局里这个英雄拿每张牌的表现，在同一颜色里从好到差分四档：首选、不错、一般、少选。统计只看单张牌，不含和已拿强化、出装的搭配。\n" + aug_hint +
                      "\n怎么用：先拿数据最好的那张当首选，再用这局的装备、已拿强化和对手去检验。只有说得出具体理由才改选别的，理由要落到这局的某件装备、某个强化或某个对手，“更通用”“更稳”这类话不算。改选时 not_best 必须写。数据里标少选的牌，没有很强的配合不要排第一。voice 不念档次和局数。")
                     if trigger == "augment" else "【这个英雄的强化倾向】来自国服大量对局的统计，只表示倾向，要结合这局的装备和对手判断：\n" + aug_hint)
        if said:
            P.append("刚才已经说过，别重复：" + " / ".join(x[:40] for x in said[-4:]))
        if local_said:
            P.append(f"本地已经提醒过：{local_said}。voice 换一件事说。")
        P.append(f"只回答【{job_id}】这一条。前面没答完的提问已经作废，不用补答。" + ("附图是读取当时可见的游戏画面。结合能看清的站位、兵线、地形、阵形和牌面给建议，不能把过去画面当作实时事实。不要转述昵称或聊天。看不清的细节不要猜。" if image else "这次没有截图，直接按文字判断。") + '输出：\n```text\n{"id": "' + job_id + '",\n' + schema + "}\n```")
        return "\n\n".join(P)


def recap_prompt(job_id: str, rep: Dict[str, Any], keys: Dict[str, str], char: str, old: Optional[List[str]] = None) -> str:
    d = "；".join(f"{x['clock']} Lv{x['level']} 被{'、'.join(x['by'][:3]) or '未知'}击杀，身上{x['gold']}金，活了{x['alive']:.0f}秒" for x in rep["deaths"])
    en = "；".join(f"{e['champ']}（{'、'.join(e['items'][:6])}）" for e in rep["enemies"])
    return "\n\n".join([
        f"【{job_id}】这局打完了，给玩家做赛后复盘。数据来自官方接口，是准确的，没给的信息不要编。",
        f"说话风格：{PERSONA.get(char, PERSONA['gemini'])}。技能只用键位 {keys['Q']}/{keys['W']}/{keys['E']}/{keys['R']}。",
        f"{rep['mode_cn']}，{rep['champ']}，{rep['result'] or '胜负未知'}，{rep['clock']}，比分{rep['score']}，{rep['kda']}，参团{rep['kp']}%\n"
        f"出装：{'、'.join(rep['items']) or '无'}；结束时剩{rep['gold_left']}金，最多攒到{rep['max_gold']}金；带着3000金以上阵亡{rep['rich_deaths']}次；活不到25秒又阵亡{rep['short_lives']}次\n"
        f"买装备时间：{'；'.join(b['clock'] + ' ' + b['name'] for b in rep['buys']) or '无'}\n阵亡：{d or '无'}\n对面：{en}",
        "这个模式不能回城，只有阵亡后才能买装备，不要建议“找机会回家更新装备”。" if rep.get("mode") in MODE_RULES else "",
        "voice 先肯定具体做得好的地方或温柔地给一个下一局能做的建议，保留角色口吻，用一个英文情绪标签开头，可选 " + "/".join(MOODS) + "。",
        ("以前的教训：" + "；".join(old[-3:])) if old else "",
        '只输出一个 JSON，放在 ```text 代码块里：\n```text\n{"id": "' + job_id + '",\n"voice": "[情绪] 一句话总结，20到45字",\n"good": ["做得好的1到2点，要有数据依据"],\n"fix": "最影响胜负的一个问题，以及怎么改，80字内",\n'
        '"lesson": "下次玩这个英雄开局要提醒自己的一句话，30字内",\n"drill": "下局只练的一个动作，25字内",\n"build": "这局出装哪里可以更好，60字内"}\n```',
    ]).replace("\n\n\n\n", "\n\n")


class VariantPicker:
    """同一类更新轮流用几种写法，按“发出到拿到第一句话”的真实耗时挑快的，之后偶尔复查。"""
    NAMES = {"text": "完整数据，不带图", "brief": "精简数据，不带图", "image": "完整数据，原分辨率截图"}

    def __init__(self, saved: Optional[Dict[str, List[float]]] = None, need: int = 6):
        self.s: Dict[str, List[float]] = {k: list((saved or {}).get(k, []))[-30:] for k in self.NAMES}
        self.bad: Counter = Counter()
        self.need, self.turn = need, 0

    def pick(self) -> str:
        self.turn += 1
        short = [k for k in self.NAMES if len(self.s[k]) + self.bad[k] < self.need]
        if short:
            return min(short, key=lambda k: len(self.s[k]) + self.bad[k])
        if self.turn % 10 == 0:
            others = [k for k in self.NAMES if k != self.best()]
            return others[(self.turn // 10) % len(others)]
        return self.best()

    def best(self) -> str:
        med = {k: statistics.median(v[-15:]) for k, v in self.s.items() if len(v) >= 3}
        if not med:
            return "text"
        fast = min(med.values())
        # 差距在 10% 以内时，选信息更全的
        for k in ("image", "text", "brief"):
            if k in med and med[k] <= fast * 1.10:
                return k
        return min(med, key=med.get)

    def add(self, variant: str, sec: float, ok: bool = True) -> None:
        if variant in self.s:
            if ok and 0.3 < sec < 120:
                self.s[variant].append(round(sec, 2))
                del self.s[variant][:-30]
            elif not ok:
                self.bad[variant] += 1

    def table(self) -> List[Dict[str, Any]]:
        return [{"key": k, "name": n, "n": len(self.s[k]), "median": round(statistics.median(self.s[k][-15:]), 1) if self.s[k] else None, "bad": self.bad[k]} for k, n in self.NAMES.items()]


# ---------------------------------------------------------------- 读 Gemini 的回复
def extract_json(raw: str, want: str = "") -> Optional[Dict[str, Any]]:
    """取出回复里的 JSON。Gemini 有时把上一条作废的提问也补答一遍，所以优先取编号对得上的那个。"""
    s, dec, idx, first = str(raw or ""), json.JSONDecoder(strict=False), 0, None
    while True:
        pos = s.find("{", idx)
        if pos < 0:
            return first
        try:
            obj, end = dec.raw_decode(s, pos)
            if isinstance(obj, dict) and ({"voice", "now", "headline", "ranking"} & set(obj)):
                if not want or str(obj.get("id") or "").strip() == want:
                    return obj
                first = first or obj
            idx = max(pos + 1, end)
        except ValueError:
            idx = pos + 1


def repair_json(raw: str, want: str = "") -> Optional[Dict[str, Any]]:
    """回复被截断时，把已经写完整的字段救回来。"""
    s = str(raw or "")
    ids = [m.start() for m in re.finditer(r'\{\s*"id"\s*:\s*"', s)]
    pos = next((p for p in ids if want and re.match(r'\{\s*"id"\s*:\s*"' + re.escape(want), s[p:])), s.find("{"))
    if pos < 0:
        return None
    s = s[:next((p for p in ids if p > pos), len(s))]
    out: Dict[str, Any] = {}
    dec = json.JSONDecoder(strict=False)
    for m in re.finditer(r'"(id|voice|now|why|lesson|buy_why|drill|reroll|not_best|buy_next|skill_prio|threats|choices|ranking|aug_plan|good|fix|build)"\s*:\s*', s[pos:]):
        try:
            out[m.group(1)], _ = dec.raw_decode(s, pos + m.end())
        except ValueError:
            pass
    return out if "voice" in out or "now" in out else None


def _txt(v: Any, n: int) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def aug_name(data: Data, name: Any) -> str:
    """强化名字对回官方表。空格、感叹号、冒号写法不同也认，对不上返回空。"""
    nm, bare = _txt(name, 24), lambda x: re.sub(r"[\s！!：:·\-，,。]+", "", x)
    if nm in data.augments:
        return nm
    same = next((a for a in data.augments if bare(a) == bare(nm)), "")
    return same or next(iter(difflib.get_close_matches(nm, data.augments, n=1, cutoff=0.8)), "")


def normalize(obj: Dict[str, Any], data: Data, keys: Dict[str, str], alt: bool = False) -> Dict[str, Any]:
    """只留下认识的字段；装备名对不上官方表的单独列出，不混进购物清单。"""
    back = {v: k for k, v in keys.items() if k in SLOTS}
    out: Dict[str, Any] = {}
    for k, n in (("voice", 160), ("now", 60), ("why", 500), ("lesson", 200), ("buy_why", 200), ("drill", 60), ("reroll", 60), ("not_best", 120), ("fix", 240), ("build", 200)):
        if obj.get(k):
            out[k] = _txt(obj[k], n)
    if not out.get("now") and obj.get("headline"):
        out["now"] = _txt(obj["headline"], 60)
    buys = obj.get("buy_next") if isinstance(obj.get("buy_next"), list) else re.split(r"[、，,>→]+", str(obj.get("buy_next") or ""))
    good, bad = [], []
    for b in buys[:7]:
        nm = _txt(b.get("name") if isinstance(b, dict) else b, 30)
        iid = purchase_id(data, nm, alt)
        if iid and data.items[iid]["buy"]:
            if data.items[iid]["n"] not in good:
                good.append(data.items[iid]["n"])
        elif nm:
            bad.append(nm)
    if good:
        out["buy_next"] = good[:5]
    if bad:
        out["unknown_items"] = bad
    pr = [back.get(str(x).strip().upper()[:1]) for x in (obj.get("skill_prio") or [])] if isinstance(obj.get("skill_prio"), list) else []
    pr = [x for x in pr if x in ("Q", "W", "E")]
    if len(set(pr)) == 3:
        out["skill_prio"] = list(dict.fromkeys(pr))
    for k, a, b in (("threats", "who", "why"), ("choices", "do", "when")):
        rows = [{a: _txt(x.get(a), 60), b: _txt(x.get(b), 90)} for x in (obj.get(k) or []) if isinstance(x, dict) and x.get(a)] if isinstance(obj.get(k), list) else []
        if rows:
            out[k] = rows[:3]
    if isinstance(obj.get("ranking"), list):
        rk = []
        for x in obj["ranking"][:4]:
            if isinstance(x, dict) and x.get("name"):
                nm = _txt(x["name"], 24)
                near = aug_name(data, nm)
                rk.append({"name": near or nm, "known": bool(near), "tier": data.augments.get(near, ""), "grade": _txt(x.get("grade"), 6), "why": _txt(x.get("why"), 90)})
        if rk:
            out["ranking"] = rk
    pl = obj.get("aug_plan")
    if isinstance(pl, dict) and (pl.get("dir") or pl.get("want")):
        want = []
        for x in (pl.get("want") if isinstance(pl.get("want"), list) else [])[:8]:
            nm = aug_name(data, x.get("name") if isinstance(x, dict) else x)
            if nm and nm not in want:
                want.append(nm)
        out["aug_plan"] = {"dir": _txt(pl.get("dir"), 24), "why": _txt(pl.get("why"), 160), "avoid": _txt(pl.get("avoid"), 60), "want": want[:6]}
    if isinstance(obj.get("good"), list):
        out["good"] = [_txt(x, 90) for x in obj["good"][:3] if x]
    return out


def parse_reply(raw: str, job_id: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """返回（内容，问题说明）。编号对不上说明是别的回复，直接不用。"""
    obj, note = extract_json(raw, job_id), ""
    if obj is None or (job_id and str(obj.get("id") or job_id).strip() != job_id):
        half = repair_json(raw, job_id)
        if half and (obj is None or half.get("id") == job_id):
            obj, note = half, "回复没写完，救回已完成的部分"
        if obj is None:
            return None, "回复里没有可用的 JSON"
    rid = str(obj.get("id") or "").strip()
    if rid and job_id and rid != job_id:
        return None, f"编号对不上（收到 {rid[:12]}，等的是 {job_id}），是旧回复"
    return obj, note


def now_mono() -> float:
    return time.monotonic()
