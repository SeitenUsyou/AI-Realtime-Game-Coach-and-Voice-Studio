"""文字 → 情绪名，以及情绪名 → 参考片段。教练、语音伴侣、游戏批量共用。"""
import itertools
import re
from pathlib import Path

MOODS = ("urgent", "angry", "excited", "playful", "happy", "proud", "tease", "calm", "sweet", "gentle", "sad")
# 缺某种情绪时，按相近程度往后找
NEAR = {
    "urgent": ("angry", "excited"), "angry": ("urgent", "proud"), "excited": ("happy", "playful"),
    "playful": ("tease", "happy"), "happy": ("playful", "excited"), "proud": ("tease", "playful"),
    "tease": ("proud", "playful"), "calm": ("gentle",), "sweet": ("gentle", "calm"),
    "gentle": ("sweet", "calm"), "sad": ("gentle", "calm", "sweet"),
}
SPEED = {"urgent": .94, "angry": .95, "excited": .98, "calm": 1.01, "sweet": 1.03, "gentle": 1.04, "sad": 1.05}
# 从上到下先中先得
RULES = (
    ("urgent", "快往后|往后退|往后拉|快退|退到队友|赶紧[退躲跑]|别被(钩|抓)|随时能把你|快撤|小心|别上|危险|秒了|残血|预警|绕后|快跑|交闪|快躲|快退|撑住"),
    ("sad", "对不起|抱歉|难过|想哭|遗憾|再也|舍不得|丢下|孤单"),
    ("excited", "五杀|四杀|三杀|连杀|推平|拿下|哇塞|太秀|绝了|起飞|大赚|恭喜|赢了|通关|卧槽|好家伙|太强"),
    ("angry", "气死|可恶|讨厌|闭嘴|滚|怼|不许"),
    ("proud", "哼|笨蛋|本座|那当然|不愧是|认可"),
    ("tease", "才怪|就这|不会吧|贪心|罚你|嘿嘿|才不是"),
    ("gentle", "辛苦|休息|别怕|慢慢|没关系|抱抱|晚安|陪你|谢谢"),
    ("sweet", "主人|稳住|发育|喜欢|推荐|建议|别急"),
    ("happy", "哈哈|开心|好耶|太好了|好吃"),
)
GAME = {  # 游戏表里的 mood 与电台场合
    "quiet": "calm", "think": "calm", "diary": "gentle", "comfort": "gentle", "sorry": "sad", "shy": "sweet",
    "yawn": "gentle", "laugh": "happy", "cheer": "excited", "celebrate": "excited", "idea": "playful",
    "surprised": "excited", "pout": "proud", "salute": "proud", "done": "happy",
    "praise": "happy", "streak": "excited", "wave_clear": "happy", "victory": "excited", "line_clear": "excited",
    "hurt": "urgent", "shield_zero": "urgent", "low_hp": "urgent", "reload_empty": "urgent", "extra_wave": "urgent",
    "stop_elite": "urgent", "stop_boss": "urgent", "defeat": "gentle", "restart_after_loss": "gentle",
    "stop_rest": "gentle", "easter": "playful", "offtopic": "tease", "same_route": "tease", "changed_mind": "tease",
}


TAGS = {  # 回复里偶尔会把情绪写成中文标签
    "urgent": "担心|紧张|着急|焦急|紧急|惊慌|警告|担忧|急|警惕", "angry": "生气|愤怒|不满|气愤", "excited": "兴奋|激动|惊喜|惊讶", "playful": "俏皮|调皮|活泼|元气",
    "happy": "开心|高兴|快乐|笑", "proud": "得意|骄傲|傲娇|自信|自豪|笃定", "tease": "调侃|坏笑|吐槽|嘲讽|打趣", "calm": "平静|冷静|认真|严肃|淡定|沉稳",
    "sweet": "甜|甜美|害羞|撒娇", "gentle": "温柔|安慰|鼓励|心疼|轻声|小声|温和", "sad": "难过|伤心|遗憾|委屈|失落",
}


def split_tag(text):
    """句首的 [开心]、【担心】、[happy]、（小声）是标记，不能念出来。返回（要念的话，情绪名或空）。"""
    m = re.match(r"\s*[\[【(（]\s*([\u4e00-\u9fff]{1,6}|[A-Za-z_]{3,16})\s*[\]】)）]\s*[：:]?\s*", text or "")
    if not m:
        return text, ""
    tag = m.group(1).lower()
    if tag in {"情绪", "mood"}:
        return text[m.end():], ""
    if tag in MOODS:
        return text[m.end():], tag
    if tag in GAME:
        return text[m.end():], GAME[tag]
    tone=next((k for k,v in TAGS.items() if re.fullmatch(v,tag)), "")
    return (text[m.end():],tone) if tone else (text,"")


def detect(text, tag=None):
    text, own = split_tag(text)
    tag = (tag or own).strip().lower()
    if tag in MOODS:
        return tag
    if tag in GAME:
        return GAME[tag]
    # 描述对方残血、保留闪现和赛后复盘不等于当前危险。
    cleaned = text or ""
    if re.search(r"^(这局|上局|刚才|上一波|复盘)",cleaned) and not re.search(r"现在|快退|快撤",cleaned):
        return "gentle" if re.search("失误|阵亡|下次|别急|没关系", cleaned) else "calm"
    cleaned=re.sub(r"(?:对面|敌人|对方|敌方|他们|他|她)(?:已经|都|快|是|的)?残血|(?:没|不|别|不用|不要|先别|不必|无需|不急着|不需要)交闪(?:现)?|没有危险|不危险|危险已解除","",cleaned)
    if re.search(r"^(撤|先退|躲开|快拉开|拉开距离)|往后走|先撤|马上后退|先躲|快走",cleaned):
        return "urgent"
    if re.search(r"^(先选|拿左边|拿右边|拿中间|推荐|选中间|选右边|选左边|优先|首选)",cleaned) and not re.search("快退|快躲|小心",cleaned):
        return "playful"
    for mood, words in RULES:
        if re.search(words, cleaned):
            return mood
    return "playful" if re.search("[！!～~]", text or "") else "calm"


def coach_tone(text, tag="", *, source="", topic="", char="gemini"):
    """明确标签优先。无标签时先看语义，再按播报场合补上角色语气。"""
    if source == "试听" and tag == "natural":
        return "natural"
    chosen = detect(text, tag)
    if tag in MOODS or split_tag(text)[1]:
        return chosen
    if source == "选强化":
        # 牌名中的“残血、交闪、连杀”不能单独触发战斗警报。
        if re.search("起飞|绝了|大赚|太强|太合适|太赚", text):
            return "excited"
        return "playful" if chosen == "playful" else "proud"
    if source == "本地" and topic == "augment":
        return "excited" if char == "gemini" else "proud"
    if source == "本地" and topic == "skill" and "升级" in text:
        return "happy"
    if source == "本地" and topic == "gold" and "够啦" in text:
        return "happy"
    if chosen != "calm":
        return chosen
    if source == "阵亡分析":
        return "gentle"
    if source == "赛后复盘":
        return "proud" if re.search("漂亮|做得好|打得好|稳稳", text) else "gentle"
    if source == "开局讲解":
        return "happy" if char == "gemini" else "proud"
    if source == "本地":
        if topic == "skill":
            return "playful" if char == "gemini" else "calm"
        if topic == "gold":
            return "gentle" if "复活" in text else "happy" if "啦" in text else "sweet"
    if source == "F6 提问":
        return "proud" if re.search("先|抓|跟|可以|压|留", text) else "playful" if char == "gemini" else "calm"
    return chosen


def enemy_tone(kind, text):
    """区分眼前威胁、复活提醒和普通情报，避免把每件装备都喊成警报。"""
    if kind in {"six", "top"} or detect(text) == "urgent":
        return "urgent"
    if kind == "back":
        return "gentle"
    if kind in {"swap", "intro"}:
        return "proud"
    if kind == "ahead":
        return "calm"
    if kind == "item":
        return "proud" if re.search("先|留|等|打|绕|别|躲", text) else "calm"
    return "calm"


class Bank:
    """emo_clips/<角色>/<情绪>.wav、<情绪>_2.wav …；同一情绪轮流用，听感不重复。"""

    def __init__(self, root):
        self.root = Path(root)
        self.turn = {}

    def _rotate(self, clips):
        key = str(clips[0])
        it = self.turn.setdefault(key, itertools.count())
        return str(clips[next(it) % len(clips)])

    def _clips(self, folder, mood):
        first = folder / f"{mood}.wav"
        rest = sorted(folder.glob(f"{mood}_[0-9]*.wav"))
        return ([first] if first.is_file() else []) + rest

    def like(self, path):
        """给的是库里的片段就换着用它的兄弟片段，其他路径原样返回。"""
        p = Path(path)
        if self.root.resolve() not in p.resolve().parents:
            return str(p)
        clips = self._clips(p.parent, re.sub(r"_\d+$", "", p.stem))
        return self._rotate(clips) if clips else str(p)

    def pick(self, char, mood):
        """相近的情绪也没有时返回 None：用角色参考音本来的语气，好过用错情绪。"""
        folder = self.root / char
        for m in (mood, *NEAR.get(mood, ())):
            clips = self._clips(folder, m)
            if clips:
                return self._rotate(clips)
        return None


def char_of(path):
    s = str(path).lower().replace("\\", "/")
    if "catgirl" in s or "/gemini" in s:
        return "gemini"
    for c in ("claude", "deepseek", "grok", "kimi", "qwen", "gpt"):
        if c in s:
            return c
    return ""


# 用同一角色已有的片段表达相近情绪，不引入其他人的参考音。
_BACKUP = {
    "calm": ("gentle",), "gentle": ("sweet","calm"), "sad": ("gentle","calm"),
    "playful": ("tease","happy","proud"), "tease": ("playful","proud"), "proud": ("tease","playful"),
    "sweet": ("gentle","calm"), "angry": ("urgent",), "urgent": ("excited","angry"),
    "excited": ("happy","playful"), "happy": ("playful","sweet","excited"),
}
def tune(payload, assets, char, *, adaptive=False):
    """只选当前角色下实际存在的文件。旧服务仍可能在同组内轮换参考片段。"""
    mood = payload.get("mood") or "calm"
    root = Path(assets) / "emo_clips"
    payload.pop("emo_audio_prompt", None)
    if char not in {"gpt","gemini","grok","claude","kimi","deepseek","qwen"} or mood not in (*MOODS, "natural"):
        return "natural"
    amount = max(.2, min(1., float(payload.get("emo_alpha",.72))))
    candidates = () if mood == "natural" else (mood, *_BACKUP.get(mood,()))
    for actual in candidates:
        files = Bank(root)._clips(root / char, actual)
        if not files:
            continue
        seed = payload.get("seed")
        file = files[int(seed) % len(files)] if seed is not None else files[0]
        payload["emo_audio_prompt"] = str(file)
        if mood != actual:
            amount *= .88 if mood == "gentle" else .78
        elif adaptive:
            amount *= {"urgent":1.06, "angry":.85, "playful":.95, "calm":.92}.get(mood,1.)
        payload["emo_alpha"] = round(max(.2,min(1.,amount)),3)
        return actual
    # 旧版服务缺少禁用情绪选材的开关，不传片段时会再选一次。
    # 仅在平静和温柔均缺失时用 calm 取得原声，否则明确指定说话人自己。
    if payload.get("spk_audio_prompt"):
        payload["mood"] = "calm"
        if any(Bank(root)._clips(root / char, m) for m in ("calm", "gentle")):
            payload["emo_audio_prompt"] = payload["spk_audio_prompt"]
    return "natural"
