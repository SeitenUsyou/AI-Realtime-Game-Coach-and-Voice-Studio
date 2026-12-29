"""Coaching for a user-supplied JSON feed, key remapping and the optional local model."""
import json
import re
import threading
import time
from pathlib import Path

from . import links, moods
from .review import number
from .speech_gate import SpeechGate

DEFAULT_KEYS = dict(Q="Q", W="W", E="E", R="R", S1="D", S2="F")


def keymap(raw=None):
    values = dict(DEFAULT_KEYS)
    if isinstance(raw, dict):
        values.update({k: str(raw[k]).upper() for k in values if k in raw})
    if len(set(values.values())) != 6 or not all(re.fullmatch("[A-Z0-9]", k) for k in values.values()):
        raise ValueError("请使用六个不同的字母或数字键")
    return values


def remap(line, source, target):
    """Translate one time, even if two source keys have swapped places."""
    table = {source[slot]: key for slot, key in target.items()}
    def convert(match):
        word = match[0]
        if word.isdigit() or word in {"CD", "CC", "AD", "ADC", "DPS", "KDA", "DEF"}:
            return word
        return "".join(table[c] for c in word) if all(c in table for c in word) else word
    return re.sub(r"(?<![A-Za-z0-9_])[A-Z0-9]{1,6}(?![A-Za-z0-9_])", convert, line)


def event(raw):
    if not isinstance(raw, dict):
        raise ValueError("需要一个对局 JSON 对象")
    clock = str(raw.get("clock", ""))
    if not re.fullmatch(r"\d{1,3}:[0-5]\d", clock):
        raise ValueError("对局时间应使用 mm:ss")
    return dict(clock=clock, hp=number(raw.get("hp"), "生命百分比", 100),
                allies=number(raw.get("allies"), "队友人数", 99),
                enemies=number(raw.get("enemies"), "对手人数", 99),
                level=number(raw.get("level"), "等级", 999),
                unspent=bool(raw.get("unspent") is True), combat=bool(raw.get("combat") is True))


def still_current(before, after):
    def seconds(frame):
        minutes, sec = map(int, frame["clock"].split(":"))
        return minutes * 60 + sec
    elapsed = seconds(after) - seconds(before)
    if "dead" in before:
        return (0 <= elapsed < 8 and abs(before["hp"] - after["hp"]) <= 20
                and (before["hp"] <= 30) == (after["hp"] <= 30)
                and after["gold"] >= before["gold"] - 100
                and all(before[k] == after[k] for k in ("dead", "level", "allies_alive", "enemies_alive")))
    return (0 <= elapsed <= 8 and abs(before["hp"] - after["hp"]) <= 8
            and (before["hp"] <= 30) == (after["hp"] <= 30)
            and (before["hp"] == 0) == (after["hp"] == 0)
            and all(before[k] == after[k] for k in ("level", "allies", "enemies", "combat", "unspent")))


ADVICE_EN = {
    "dead": ("Waiting to respawn. Think back to where you stood.", "Check where your team is first, then decide which side to enter from."),
    "low": ("{hp}% health left. Mind the next burst.", "See if an ally can cover you, and keep a dash or move somewhere safe."),
    "fewer": ("It is {near} against {enemies} here. Keep a way out.", "Check how far away your team is, or step back and wait for them."),
    "level": ("You levelled up. How do you want to play the next wave?", "Rank up something to poke with, or something to stay safe."),
    "fight": ("Watch where your front line is and stay in reach of your team.", "Look out for crowd control and leave yourself room for the next hit."),
    "free": ("You have a moment. Look at the next target.", "Tidy up your items, or agree on where to group next."),
}


def advice(frame, lang="zh"):
    if lang == "en":
        near, enemies = frame["allies"] + 1, frame["enemies"]
        key, tone = (("dead", "gentle") if not frame["hp"] else ("low", "urgent") if frame["hp"] <= 30 else
                     ("fewer", "urgent") if enemies > near else
                     ("level", "playful") if frame["unspent"] and not frame["combat"] else
                     ("fight", "proud") if frame["combat"] else ("free", "calm"))
        line, why = ADVICE_EN[key]
        return line.format(hp=frame["hp"], near=near, enemies=enemies), why, tone
    hp, near, enemies = frame["hp"], frame["allies"] + 1, frame["enemies"]
    if not hp:
        return "阵亡等待中，回想一下刚才的站位。", "复活后先看队伍位置，再决定从哪一侧入场。", "gentle"
    if hp <= 30:
        return f"剩余生命 {hp}%，小心下一轮伤害。", "观察队友能否掩护，保留位移或向安全位置靠近。", "urgent"
    if enemies > near:
        return f"附近是 {near} 打 {enemies}，留意退路。", "看看队友的支援距离，也可以先拉开等人。", "urgent"
    if frame["unspent"] and not frame["combat"]:
        return "刚升级，下一波想怎么打？", "可以加强消耗，也可以补足自保。看看哪一种更适合现在的阵容。", "playful"
    if frame["combat"]:
        return "留意前排的位置，跟队友保持能互相支援的距离。", "观察控制技能和自己的走位，给下一次输出留下空间。", "proud"
    return "现在有空档，看一眼下一处目标。", "可以整理装备，也可以和队友确认下一轮集合的位置。", "calm"


def local_ai(frame, model, lang="zh"):
    context = ("你是中文游戏陪练。根据已知的当前局面提供两种思路，不能代替玩家选择。"
               "hp 是生命百分比，allies 是附近队友数，不含自己，enemies 是可见对手数，gold 是手里没花的金币，"
               "allies_alive 和 enemies_alive 是双方存活人数，dead 表示自己正在等待复活。"
               "技能仅用 Q W E R，召唤师技能用 D F。不要猜测未给出的技能状态、冷却时间或敌方位置。"
               '只返回 JSON，voice 为简短口播，why 为一句解释。当前局面 ' + json.dumps(frame))
    if lang == "en":
        context = ("You are a friendly game coach. Use only the known situation below and offer two options. "
                   "Never decide for the player. hp is a health percentage, allies counts nearby allies without the player, "
                   "enemies counts visible enemies, gold is unspent gold, allies_alive and enemies_alive count living players, "
                   "dead means the player is waiting to respawn. Do not guess abilities, cooldowns or enemy positions. "
                   'Return JSON only: "voice" is one short spoken line and "why" is one sentence. Situation ' + json.dumps(frame))
    data = links.local(11434, "/api/chat", dict(model=model, stream=False, format="json",
                       messages=[dict(role="user", content=context)]), timeout=18)
    try:
        obj = json.loads(data["message"]["content"])
        if not all(isinstance(obj[k], str) and obj[k].strip() for k in ("voice", "why")):
            raise ValueError
        line, tag = moods.split_tag(obj["voice"][:150])
        return line, obj["why"][:300], moods.detect(line, tag)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("本机模型没有返回可用的建议") from exc


def bridge_view(keys):
    if not links.online(9884):
        raise ValueError("请先打开副屏教练，或切换到演示模式")
    state = links.local(9884, "/api/state")
    source = keymap(state.get("cfg", {}).get("keys"))
    current = state.get("live") or {}
    me = current.get("me") or {}
    card = state.get("card") or {}
    sound = state.get("voice") or {}
    line = sound.get("line") or card.get("now") or (state.get("said") or [{}])[0].get("text")
    line = str(line or "正在等待教练回答") if current else "教练已连接，等待对局开始。"
    detail = str(card.get("why") or "实战语音由副屏教练播放。") if current else "开启游戏后自动更新，也可以到复盘页读取上一场。"
    stats = current.get("stats") or {}
    hp = round(100 * stats["hp"] / stats["max_hp"]) if stats.get("max_hp") and "hp" in stats else None
    return dict(clock=current.get("clock") or "--:--", level=me.get("level"), hp=hp, allies=None,
                enemies=None, line=remap(line[:240], source, keys), why=remap(detail[:300], source, keys),
                mood=moods.detect(line), source="本机副屏", playing=bool(current), announce=False,
                external_voice=bool(sound.get("on")), customized=source != keys)


def from_file(path):
    p = Path(path)
    try:
        if p.stat().st_size > 8192 or time.time() - p.stat().st_mtime > 10:
            raise ValueError("数据已过期或文件过大，等待新的一帧")
        with p.open("rb") as src:
            return event(json.loads(src.read(8193)))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("暂时读不到有效对局文件") from exc


class Feed:
    def __init__(self):
        self.lock = threading.Lock()
        self.gate = SpeechGate()
        self.last_clock = -1
        self.source = ""

    def update(self, frame, keys, source, ai=None, lang="zh"):
        line, why, tone = ai or advice(frame, lang)
        seconds = sum(int(n)*w for n, w in zip(frame["clock"].split(":"), (60, 1)))
        with self.lock:
            if source != self.source or seconds < self.last_clock - 15:
                self.gate = SpeechGate()
            self.source, self.last_clock = source, seconds
            now = time.monotonic()
            result = self.gate.check(line, 3 if tone == "urgent" else 2, now, frame["combat"])
            if result["ok"]:
                self.gate.spoken(result["text"], result["topic"], now)
        return dict(**frame, line=remap(line, DEFAULT_KEYS, keys), why=remap(why, DEFAULT_KEYS, keys),
                    mood=tone, source=source, announce=result["ok"], playing=True)
