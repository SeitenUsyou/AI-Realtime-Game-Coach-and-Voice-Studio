"""Speech scheduling and repetition guard from the original second-screen coach."""
import re
from collections import Counter, deque
from typing import Any, Dict, Tuple
from .moods import split_tag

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


CJK = re.compile(r"[\u3400-\u9fff]")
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
    if not CJK.search(text):
        limit *= 3  # An English line needs about three times as many characters
    if len(text) <= limit:
        return text
    ends = [m.end() for m in re.finditer(r"[。！？!?~～；;]+|\.(?=\s|$)", text)]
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
    if not CJK.search(a + b):
        x, y = (Counter(re.findall(r"[a-z0-9']+", s.lower())) for s in (a, b))
        total = min(sum(x.values()), sum(y.values()))
        return sum((x & y).values()) / total if total else 0.0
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
