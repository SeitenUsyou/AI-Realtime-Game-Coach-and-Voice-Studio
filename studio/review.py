"""Normalize completed match summaries. Never forward the original document."""
import json
import re

from . import moods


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


def local_review(row):
    """Explain which inputs informed each tip. No LLM is required for this path."""
    k, d, a = map(int, row["kda"].split("/"))
    kp = row["kp"]
    prefix = f"这局用{row['champ']}，" if row["champ"] != "本局" else "这局"
    if kp >= 65:
        observation = f"参团率达到 {kp}%，你参与了队伍大部分击杀。"
    elif a > k:
        observation = f"拿到 {a} 次助攻，多于自己的 {k} 次击杀。可以回看这些配合是怎么开始的。"
    elif k + a:
        observation = f"参与了 {k + a} 次击杀。挑一波打得顺的团战，看看当时队友站在哪里。"
    else:
        observation = "本局没有击杀或助攻记录，先从第一波团队交战看起。"
    if row.get("short_lives", 0):
        focus = f"有 {row['short_lives']} 次存活不超过 25 秒。回看重新入场时，队友是否能跟上。"
        drill = "下局复活后，先数一遍身边能支援的队友，再决定进场时机。"
    elif row.get("rich_deaths", 0):
        focus = f"有 {row['rich_deaths']} 次阵亡时手里至少有 3000 金。复盘购买窗口和装备差距。"
        drill = "下局每次能买装备时，先核对余额和下一件装备的价格。"
    elif d >= 6:
        focus = f"本局阵亡 {d} 次。挑最后两次，比较交战前队友的距离和撤退路线。"
        drill = "下局团战前，先给自己找一条能撤回队友身边的路。"
    elif kp < 50:
        focus = f"参团率为 {kp}%。回看一次没参与的团战，分清当时是换到了资源，还是错过了支援。"
        drill = "下局离队前，看一眼队友的位置和接下来的目标。"
    else:
        focus = f"击杀和助攻合计 {k + a} 次，阵亡 {d} 次。找一波成功的配合，复盘第一步。"
        drill = "下局开团前，先确认自己想跟上哪一名队友。"
    tone = "proud" if row["result"] == "胜" else "gentle"
    line = prefix + (f"参团率 {kp}%，跟队的节奏不错！" if kp >= 65 else f"参与了 {k + a} 次击杀。") + drill
    return dict(source="本地规则", good=observation, fix=focus, drill=drill, voice=line, mood=tone)


def normalize_review(ai, row, source):
    """Accept only text, ignoring tool requests, markup and extra fields."""
    if not isinstance(ai, dict):
        raise ValueError("模型没有返回结构化复盘")
    output = local_review(row)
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


def prompt(row):
    return ("你是中文赛后复盘教练。只根据下面的统计给建议，未知事件不要编造，"
            "不推断输赢原因，不臆测玩家身份。技能键 Q W E R，召唤师键 D F。只返回 JSON 对象。good 写有数据依据的一点，"
            "fix 提出一个回看问题，drill 写一个能练的动作，voice 写一句可直接朗读的鼓励和练习，"
            "voice 用 [温柔] 或 [自信] 等情绪开头，正文限 70 字。数据为 "
            + json.dumps(row, ensure_ascii=False))
