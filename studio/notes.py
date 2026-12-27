"""Detailed notes: longer written explanations beside the short spoken cue.

The voice stays quick because the two never wait for each other. A note is written from the match
data at a few moments. When a local model is on, it adds its own part later from a second thread.
"""
import json
import re
import threading

from . import cues, links

GAP, SOON = 75, 40  # Seconds of match time between two notes, and the shorter wait after a death
ROUTINE = 300       # Write one anyway after this long
KEEP = 60
WHY = {
    "death": ("阵亡", "You died"), "level": ("大招升级", "Ultimate level"), "objective": ("大型目标", "Objective"),
    "inhibitor": ("水晶", "Inhibitor"), "routine": ("定时", "Routine"), "end": ("对局结束", "Match over"),
}
RANK = ("end", "death", "objective", "inhibitor", "level", "routine")
SCORES = ("k", "d", "a", "cs")


class Notebook:
    """Collects one match. The tracker owns it and calls `see` once per snapshot."""

    def __init__(self):
        self.items, self.deaths, self.taken = [], [], dict(ours=[], theirs=[])
        self.rev, self.before, self.pending, self.last = 0, None, set(), None

    def took(self, side, name):
        self.taken[side].append(name)
        self.last = side

    def see(self, s, moments):
        if self.before is None:
            self.before = {k: s[k] for k in ("t", *SCORES)}
        self.pending.update(moments)
        waited = s["t"] - self.before["t"]
        if waited >= ROUTINE:
            self.pending.add("routine")
        if not self.pending or (waited < (SOON if "death" in self.pending else GAP) and "end" not in self.pending):
            return
        why = min(self.pending, key=RANK.index)
        self.pending.clear()
        self.rev += 1
        self.items.append(dict(
            id=self.items[-1]["id"] + 1 if self.items else 1, rev=self.rev, why=why, clock=s["clock"], since=round(waited),
            now={k: s[k] for k in (*SCORES, "gold", "level", "hp", "dead", "respawn", "team_kills", "enemy_kills", "allies", "enemies",
                                   "shop_when_dead", "t")},
            gain={k: max(0, s[k] - self.before[k]) for k in SCORES},
            deaths=[dict(d) for d in self.deaths], ours=list(self.taken["ours"]), theirs=list(self.taken["theirs"]), last=self.last, ai={}))
        del self.items[:-KEEP]
        self.before = {k: s[k] for k in ("t", *SCORES)}

    def add(self, note, lang, parts):
        """Attach the local model's part and mark the note as changed."""
        self.rev += 1
        note["ai"][lang], note["rev"] = parts, self.rev


def _span(seconds, lang):
    minutes, rest = divmod(int(seconds), 60)
    if lang == "en":
        return f"{minutes} min {rest} s" if minutes else f"{rest} s"
    return f"{minutes} 分 {rest} 秒" if minutes else f"{rest} 秒"


def _clock(seconds):
    return "%d:%02d" % divmod(max(0, int(seconds)), 60)


def _count(names, lang):
    counted = {name: names.count(name) for name in dict.fromkeys(names)}
    return ("、" if lang == "zh" else ", ").join(cues.objective(n, lang) + (f" ×{c}" if c > 1 else "") for n, c in counted.items())


def _advice(note):
    """Reuse the reviewed two-option sentences of the spoken cues."""
    now, bridge = note["now"], note["now"]["shop_when_dead"]
    edge = (now["enemies"][1] - now["enemies"][0]) - (now["allies"][1] - now["allies"][0])
    if note["why"] == "end":
        return "end"
    if note["why"] == "death":
        last = note["deaths"][-1] if note["deaths"] else {}
        return "death_short" if last.get("short") else "death_rich" if last.get("rich") else "death"
    if edge >= 2:
        return "numbers_up_bridge" if bridge else "numbers_up"
    if edge <= -2:
        return "numbers_down"
    if now["gold"] >= 3000:
        return "gold_bridge" if bridge else "gold"
    if note["why"] == "objective":
        return "objective_ours" if note["last"] == "ours" else "objective_theirs"
    return "idle"


def fresh(tracker, lang, match=None, since=0):
    """Notes the page has not seen yet. A page that knew another match gets all of them."""
    book = tracker.notes
    seen = since if match == tracker.match and isinstance(since, int) else 0
    return dict(match=tracker.match, rev=book.rev, notes=[render(n, lang) for n in book.items if n["rev"] > seen])


def render(note, lang):
    """The written part, in the language asked for."""
    en, now, gain = lang == "en", note["now"], note["gain"]
    parts = []

    def part(zh_title, en_title, lines):
        text = [line for line in lines if line]
        if text:
            parts.append(dict(title=en_title if en else zh_title, lines=text))

    lead = now["team_kills"] - now["enemy_kills"]
    ours, theirs = _count(note["ours"], lang), _count(note["theirs"], lang)
    if en:
        state = "level" if not lead else f"{abs(lead)} kills ahead" if lead > 0 else f"{abs(lead)} kills behind"
        part("", "The match", [
            f"Kills {now['team_kills']} to {now['enemy_kills']}, {state}. Alive now: {now['allies'][0]} against {now['enemies'][0]}.",
            ours and f"Your team took: {ours}.", theirs and f"They took: {theirs}."])
        part("", "Since the last note", [
            f"{_span(note['since'], lang)}: kills +{gain['k']}, deaths +{gain['d']}, assists +{gain['a']}, minions +{gain['cs']}."
            if note["since"] else "",
            f"In total {now['k']}/{now['d']}/{now['a']}, {now['cs']} minions, {now['gold']} gold in hand."])
    else:
        state = "打平" if not lead else f"领先 {lead} 个" if lead > 0 else f"落后 {-lead} 个"
        part("局势", "", [
            f"人头 {now['team_kills']} 比 {now['enemy_kills']}，{state}。现在活着的是 {now['allies'][0]} 对 {now['enemies'][0]}。",
            ours and f"我方拿到：{ours}。", theirs and f"对面拿到：{theirs}。"])
        part("和上一篇相比", "", [
            f"{_span(note['since'], lang)}里击杀 {gain['k']}，阵亡 {gain['d']}，助攻 {gain['a']}，补刀 {gain['cs']}。" if note["since"] else "",
            f"目前 {now['k']}/{now['d']}/{now['a']}，补刀 {now['cs']}，手里 {now['gold']} 金。"])

    deaths = note["deaths"]
    if deaths:
        shown = [f"{_clock(d['t'])} " + (f"with {d['gold']} gold" if en else f"带着 {d['gold']} 金")
                 + ((f", {d['alive']} s after respawning" if en else f"，复活后 {d['alive']} 秒") if d["short"] else "") for d in deaths[-5:]]
        rich, short = sum(d["rich"] for d in deaths), sum(d["short"] for d in deaths)
        pattern = []
        if rich >= 2:
            pattern.append(f"{rich} times you were carrying 3000 gold or more." if en else f"有 {rich} 次身上带着 3000 金以上。")
        if short:
            pattern.append(f"{short} came within 25 seconds of respawning." if en else f"有 {short} 次是复活后 25 秒内。")
        start = _clock(deaths[-1]["t"] - 15)
        part("阵亡", "Deaths", [("; ".join(shown) + ".") if en else "；".join(shown) + "。", " ".join(pattern) if en else "".join(pattern),
                              f"To look again after the match, open the replay at {start}." if en else f"打完想回看，可以把录像拖到 {start}。"])
    key = _advice(note)
    part("接下来可以", "Two ways to go on", [cues.CUES[key][4 if en else 3][1]])
    return dict(id=note["id"], rev=note["rev"], clock=note["clock"], why=WHY[note["why"]][en], parts=parts, ai=note["ai"].get(lang) or [])


# ---------------------------------------------------------------- the optional local model
SECTIONS = (("situation", "局势判断", "Reading the match"), ("fight", "团战思路", "Next fight"),
            ("gold", "金币怎么用", "Using your gold"), ("habit", "可以留意", "Worth watching"))
# Nobody outside the game knows whether an enemy ability is ready. Sentences that claim it are dropped.
GUESS = re.compile(r"冷却|闪现(?:已|没|还|好|刚)|(?:大招|召唤师技能)(?:已经|没了|还没|好了|就绪)|cooldown|flash is|(?:ult|ultimate) is (?:up|down|ready)|胜率|win ?rate", re.I)


def ask(note, model, lang):
    """One slow request. It never blocks the voice, the page or the tracker."""
    facts = dict(now=note["now"], since_last_note=dict(note["gain"], seconds=note["since"]), deaths=note["deaths"],
                 our_objectives=note["ours"], their_objectives=note["theirs"])
    shape = json.dumps({key: "..." for key, *_ in SECTIONS})
    if lang == "en":
        text = ("You write the detailed notes of a League of Legends coach. They are read, not spoken. Use only the facts below. "
                "Two or three sentences per section, with the reason. Offer two options and leave the choice to the player. "
                "Never guess enemy positions, abilities or cooldowns, champions or items that are not listed. "
                f"Answer in English with JSON only, in this shape: {shape} Facts: ")
    else:
        text = ("你负责写英雄联盟教练的详细笔记，给玩家看，不会念出来。只根据下面的数字，每段两三句，写清理由。"
                "给出两种做法，由玩家选。不要猜敌人的位置、技能和冷却，不要提没有给出的英雄和装备。"
                f"用简体中文回答，只返回这样的 JSON：{shape} 数字：")
    data = links.local(11434, "/api/chat", dict(model=model, stream=False, format="json",
                       messages=[dict(role="user", content=text + json.dumps(facts))]), timeout=150)
    answer = json.loads(data["message"]["content"])
    parts = []
    for key, zh, en in SECTIONS:
        raw = answer.get(key)
        if isinstance(raw, str):
            keep = [line.strip() for line in re.split(r"(?<=[。！？!?])|(?<=\.)\s", raw[:600]) if line.strip() and not GUESS.search(line)]
            if keep:
                parts.append(dict(title=en if lang == "en" else zh, lines=[(" " if lang == "en" else "").join(keep)]))
    return parts


class Writer:
    """Lets the local model write about the newest note, one at a time."""

    def __init__(self):
        self.lock, self.busy, self.tried = threading.Lock(), False, None

    def offer(self, source, model, lang):
        with source.lock:
            book = source.tracker.notes
            note = book.items[-1] if book.items else None
        with self.lock:
            if self.busy or note is None or lang in note["ai"] or self.tried == (id(book), note["id"], lang):
                return
            self.busy, self.tried = True, (id(book), note["id"], lang)
        threading.Thread(target=self._write, args=(source, book, note, model, lang), daemon=True).start()

    def _write(self, source, book, note, model, lang):
        try:
            parts = ask(note, model, lang)
            if parts:
                with source.lock:
                    book.add(note, lang, parts)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass  # The written note stays complete without the model
        finally:
            with self.lock:
                self.busy = False
