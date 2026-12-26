"""Normalize completed match summaries. Never forward the original document."""
import json
import re

from . import cues, moods


def number(value, name, limit=999):
    if type(value) is int or (isinstance(value, str) and re.fullmatch(r"[0-9]{1,5}", value)):
        if 0 <= int(value) <= limit:
            return int(value)
    raise ValueError(f"{name}应为 0 到 {limit} 的整数")


def facts(data):
    """Only these fields leave the importer, even for an old coach snapshot."""
    if not isinstance(data, dict):
        raise ValueError("需要一条对局记录")
    score = str(data.get("kda", "")).replace(" ", "")
    if not re.fullmatch(r"[0-9]{1,3}/[0-9]{1,3}/[0-9]{1,3}", score):
        raise ValueError("请按 击杀/阵亡/助攻 填写，例如 6/4/14")
    k, d, a = map(int, score.split("/"))
    result = {"Win": "胜", "Lose": "负", "胜利": "胜", "失败": "负", "胜": "胜", "负": "负"}.get(str(data.get("result")), "未知")
    label = re.sub(r"[^a-zA-Z0-9\u3400-\u9fff ·_-]", "", str(data.get("champ") or ""))[:24].strip()
    out = dict(champ=label or "本局", result=result, kda=f"{k}/{d}/{a}", kp=number(data.get("kp"), "参团率", 100))
    for field in ("rich_deaths", "short_lives"):
        if data.get(field) not in (None, ""):
            out[field] = number(data[field], "阵亡次数", d)
    if data.get("minutes") not in (None, ""):
        out["minutes"] = number(data["minutes"], "对局分钟", 200)
    if data.get("cs") not in (None, ""):
        out["cs"] = number(data["cs"], "补刀", 2000)
    if re.fullmatch(r"[A-Z0-9_]{1,16}", str(data.get("mode") or "")):
        out["mode"] = data["mode"]
    return out


def import_summary(raw):
    if not isinstance(raw, str) or len(raw) > 200_000:
        raise ValueError("请选择小于 200,000 字的单局复盘")
    raw = raw.lstrip("\ufeff \n\r\t")
    if raw.startswith("{"):
        doc = json.loads(raw)
        return facts(doc.get("facts", doc))
    # Read just the header from a Coach v3 Markdown report. Skip all chat and names.
    header = raw.split("##", 1)[0][:3000]
    title = re.search(r"^# (.+?) · .+? · (.+?)\s*$", header, re.M)
    match = re.search(r"(\d+/\d+/\d+)，参团\s*(\d+)%", header)
    rich = re.search(r"3000\s*金以上阵亡\s*(\d+)", header)
    if not title or not match:
        raise ValueError("未识别复盘。可导入教练 v3 Markdown 或示例格式的 JSON")
    return facts(dict(champ=title[1], result=title[2], kda=match[1], kp=match[2],
                      rich_deaths=rich[1] if rich else None))


def times(count):
    return {1: "once", 2: "twice"}.get(count, f"{count} times")


def choose_habit(row):
    """Pick the one thing with the clearest evidence in the numbers."""
    k, d, a = map(int, row["kda"].split("/"))
    if row.get("short_lives", 0):
        return "regroup"
    if row.get("rich_deaths", 0):
        return "spend"
    # Howling Abyss games have far more deaths, so judge them by pace.
    limit = .6 if row.get("mode") in ("ARAM", "KIWI") else .25
    if d >= 6 and (not row.get("minutes") or d / row["minutes"] >= limit):
        return "retreat"
    return "join" if row["kp"] < 50 else "follow"


def measure(row, key):
    """The number that shows whether a habit is improving. None when this match did not record it."""
    field = cues.HABITS[key][0]
    return int(row["kda"].split("/")[1]) if field == "deaths" else row.get(field)


def progress(row, previous, lang="zh"):
    """Compare this match with the one that set the habit."""
    if not isinstance(previous, dict) or previous.get("key") not in cues.HABITS or type(previous.get("value")) is not int:
        return None
    key, before = previous["key"], previous["value"]
    now = measure(row, key)
    if now is None:
        return None
    share = cues.HABITS[key][0] == "kp"
    better, same = (now > before if share else now < before), now == before
    unit = "%" if share else ""
    if lang == "en":
        name = {"rich_deaths": "deaths with 3000+ gold", "short_lives": "deaths within 25 s of respawning",
                "deaths": "deaths", "kp": "kill participation"}[cues.HABITS[key][0]]
        tail = "Same as before." if same else "That is progress." if better else "Not yet, so let us keep this one."
        text = f"{name[0].upper()}{name[1:]}: {before}{unit} → {now}{unit}. {tail}"
    else:
        name = {"rich_deaths": "带 3000 金阵亡", "short_lives": "复活 25 秒内又阵亡",
                "deaths": "阵亡", "kp": "参团率"}[cues.HABITS[key][0]]
        tail = "和上次一样。" if same else "有进步！" if better else "还没到，这个目标再练一局。"
        text = f"{name} {before}{unit or ' 次'} → {now}{unit or ' 次'}。{tail}"
    return dict(key=key, before=before, now=now, better=better, same=same, text=text)


def local_review(row, lang="zh"):
    """Explain which inputs informed each tip. No LLM is required for this path."""
    k, d, a = map(int, row["kda"].split("/"))
    kp, key = row["kp"], choose_habit(row)
    tone = "proud" if row["result"] == "胜" else "gentle"
    if lang == "en":
        name = f"This {row['champ']} game: " if row["champ"] != "本局" else "This game: "
        if kp >= 65:
            seen = f"Your kill participation was {kp}%, so you were part of most of your team's kills."
        elif a > k:
            seen = f"You had {a} assists, more than your {k} kills. Look at how those plays started."
        elif k + a:
            seen = f"You took part in {k + a} kills. Pick one good fight and look at where your team stood."
        else:
            seen = "No kills or assists this time. Start with the first team fight."
        focus = {
            "regroup": f"You died within 25 seconds of respawning {times(row.get('short_lives', 0))}. Check if your team could follow when you went back in.",
            "spend": f"You died holding 3000 gold or more {times(row.get('rich_deaths', 0))}. Look for the recall you skipped.",
            "retreat": f"You died {d} times. Compare the last two: how far away was your team, and where was your way out?",
            "join": f"Kill participation was {kp}%. Look at one fight you missed: did you gain something else, or were you just far away?",
            "follow": f"{k + a} kills and assists against {d} deaths. Find one fight that worked and look at the first step.",
        }[key]
        drill = "Next game: " + cues.habit(key, "en")
        line = name + (f"{kp}% participation, great teamwork! " if kp >= 65 else f"{k + a} kills and assists. ") + drill
        return dict(source="Built-in rules", good=seen, fix=focus, drill=drill, voice=line, mood=tone, habit=key,
                    value=measure(row, key))
    prefix = f"这局用{row['champ']}，" if row["champ"] != "本局" else "这局"
    if kp >= 65:
        seen = f"参团率达到 {kp}%，你参与了队伍大部分击杀。"
    elif a > k:
        seen = f"拿到 {a} 次助攻，多于自己的 {k} 次击杀。可以回看这些配合是怎么开始的。"
    elif k + a:
        seen = f"参与了 {k + a} 次击杀。挑一波打得顺的团战，看看当时队友站在哪里。"
    else:
        seen = "本局没有击杀或助攻记录，先从第一波团队交战看起。"
    focus = {
        "regroup": f"有 {row.get('short_lives', 0)} 次复活后不到 25 秒又阵亡。回看重新入场时，队友是否能跟上。",
        "spend": f"有 {row.get('rich_deaths', 0)} 次阵亡时手里至少有 3000 金。复盘购买窗口和装备差距。",
        "retreat": f"本局阵亡 {d} 次。挑最后两次，比较交战前队友的距离和撤退路线。",
        "join": f"参团率为 {kp}%。回看一次没参与的团战，分清当时是换到了资源，还是错过了支援。",
        "follow": f"击杀和助攻合计 {k + a} 次，阵亡 {d} 次。找一波成功的配合，复盘第一步。",
    }[key]
    drill = "下一局只练一件事：" + cues.habit(key)
    line = prefix + (f"参团率 {kp}%，跟队的节奏不错！" if kp >= 65 else f"参与了 {k + a} 次击杀。") + drill
    return dict(source="本地规则", good=seen, fix=focus, drill=drill, voice=line, mood=tone, habit=key,
                value=measure(row, key))


def normalize_review(ai, row, source, lang="zh"):
    """Accept only text, ignoring tool requests, markup and extra fields."""
    if not isinstance(ai, dict):
        raise ValueError("模型没有返回结构化复盘")
    output = local_review(row, lang)
    for key in ("good", "fix", "drill", "voice"):
        value = ai.get(key)
        if key == "good" and isinstance(value, list):
            value = " ".join(item for item in value if isinstance(item, str))
        if isinstance(value, str) and value.strip():
            output[key] = value.strip()[:260]
        elif key == "voice":
            raise ValueError("复盘里还没有 AI 口播")
    body, tag = moods.split_tag(output["voice"])
    if not body.strip():
        raise ValueError("口播为空")
    output.update(voice=body.strip(), mood=moods.coach_tone(body, tag, source="赛后复盘"), source=source)
    return output


def prompt(row, lang="zh"):
    if lang == "en":
        return ("You are a post-match coach. Use only the statistics below, never invent events, do not guess why the match was "
                "won or lost and do not guess who the players are. Return one JSON object. good: one point backed by a number. "
                "fix: one question to look back at. drill: one action to practise. voice: one encouraging line to read aloud, "
                "at most 40 words, starting with a mood tag such as [gentle] or [proud]. In result, 胜 means win, 负 means loss. "
                "Statistics: " + json.dumps(row, ensure_ascii=False))
    return ("你是中文赛后复盘教练。只根据下面的统计给建议，未知事件不要编造，"
            "不推断输赢原因，不臆测玩家身份。技能键 Q W E R，召唤师键 D F。只返回 JSON 对象。good 写有数据依据的一点，"
            "fix 提出一个回看问题，drill 写一个能练的动作，voice 写一句可直接朗读的鼓励和练习，"
            "voice 用 [温柔] 或 [自信] 等情绪开头，正文限 70 字。数据为 "
            + json.dumps(row, ensure_ascii=False))
