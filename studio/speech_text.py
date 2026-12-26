"""只处理送往语音合成的副本。游戏面板和原始对话保留原文。

IndexTTS 2.5 支持原生 <文字|发音> 标注。纯文本导出可用 phonetic=False。
"""
from __future__ import annotations

import re


_LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (
    "EY1", "B IY1", "S IY1", "D IY1", "IY1", "EH1 F", "JH IY1", "EY1 CH",
    "AY1", "JH EY1", "K EY1", "EH1 L", "EH1 M", "EH1 N", "OW1", "P IY1",
    "K Y UW1", "AA1 R", "EH1 S", "T IY1", "Y UW1", "V IY1", "D AH1 B . AH0 L . Y UW0",
    "EH1 K S", "W AY1", "Z IY1",
)))
# 技能与召唤师技能使用发布版默认映射。显示层完成自定义换键。
_KEY = re.compile(r"(?<![A-Za-z0-9_])(F(?:1[0-2]|[1-9])|[A-Za-z]|[QWERDF]{2,6})(?![A-Za-z0-9_])")
_ACRONYM = re.compile(r"(?<![A-Za-z_])(?:ADC|AD|AP|KDA|CDR|CD|TP|CC|HP|MP|AOE|DPS|MVP|BKB|AI)(?![A-Za-z_])")
_TAG = re.compile(r"(<[^|<>\n]+\|[^<>\n]+>)")
_KDA = re.compile(r"(?<![\d/])(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})(?![\d/])")
_SCORE = re.compile(r"(比分|人头比|击杀比)\s*[:：]?\s*(\d{1,3})\s*[:：]\s*(\d{1,3})(?!\d)")
_PERCENT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*[%％]")
_TIME = re.compile(r"(?<![A-Za-z0-9_.])(\d{1,4}(?:\.\d+)?)(ms|s)(?![A-Za-z0-9_])")
_UNITS = re.compile(r"(?<![\d.A-Za-z])(\d{1,4}(?:\.\d+)?)(?=毫秒|秒|分钟|金币|金[。！？，、\s]|级|层|点血|次|人头)")
_CN = "零一二三四五六七八九"
_TRANSLATE = str.maketrans("０１２３４５６７８９／", "0123456789/")
_POLYPHONES = (
    ("残血", "<残|CAN2><血|XUE4>"), ("回血","回<血|XUE4>"),
    ("吸血","吸<血|XUE4>"), ("血条","<血|XUE4>条"),
    ("重伤", "<重|ZHONG4>伤"), ("重置", "<重|CHONG2>置"), ("重生", "<重|CHONG2>生"),
    ("重做", "<重|CHONG2>做"), ("重开", "<重|CHONG2>开"), ("重叠", "<重|CHONG2>叠"),
    ("重击", "<重|ZHONG4>击"), ("参团", "<参|CAN1>团"), ("团率", "团<率|LV4>"), ("胜率", "胜<率|LV4>"), ("暴击率", "暴击<率|LV4>"), ("命中率", "命中<率|LV4>"), ("弹道", "<弹|DAN4>道"),
    ("弹幕", "<弹|DAN4>幕"), ("飞弹", "飞<弹|DAN4>"), ("弹射", "<弹|TAN2>射"),
    ("弹开", "<弹|TAN2>开"), ("长剑", "<长|CHANG2>剑"), ("成长", "成<长|ZHANG3>"),
    ("中路", "<中|ZHONG1>路"), ("击中", "击<中|ZHONG4>"), ("命中", "命<中|ZHONG4>"),
    ("晕住", "<晕|YUN1>住"), ("眩晕", "眩<晕|YUN1>"),
)


def _number(raw: str) -> str:
    """口播 0–9999 及小数。多位前导零保留逐位读法。"""
    whole, _, decimal = raw.partition(".")
    if whole.startswith("0"):
        out = "".join(_CN[int(x)] for x in whole)
    else:
        out, zero = "", False
        for place, c in enumerate(whole):
            d, power = int(c), len(whole) - place - 1
            if not d:
                zero = True
                continue
            if zero:
                out += "零"
                zero = False
            if not (power == 1 and d == 1 and not out):
                out += _CN[d]
            out += ("", "十", "百", "千")[power]
    return out + ("点" + "".join(_CN[int(x)] for x in decimal) if decimal else "")


def _key(m: re.Match) -> str:
    key = m.group()
    if key == "CD":
        return key
    if key.startswith("F") and key[1:].isdigit():
        return "<F|EH1 F>" + _number(key[1:])
    if key.islower() and m.string[m.end():m.end()+1] != "键":
        return key
    return "、".join(f"<{c}|{_LETTERS[c.upper()]}>" for c in key)


def _segment(part: str, phonetic: bool) -> str:
    s = part.translate(_TRANSLATE)
    s = re.sub(r"闭着?眼睛?(?:就|都)?(?=[选拿点冲买挑抢])", "直接", s)
    s = _KDA.sub(lambda m: "杠".join(map(_number, m.groups())), s)
    s = _SCORE.sub(lambda m: m[1] + _number(m[2]) + "比" + _number(m[3]), s)
    s = _PERCENT.sub(lambda m: "百分之" + _number(m[1]), s)
    s = re.sub(r"(?<![\d.])(\d{1,2})\s*[vV][sS]?\s*(\d{1,2})(?!\d)", lambda m:_number(m[1])+"打"+_number(m[2]),s)
    s = _TIME.sub(lambda m: _number(m[1]) + ("秒" if m[2] == "s" else "毫秒"), s)
    s = _UNITS.sub(lambda m: _number(m[1]), s)
    s = re.sub(r"(?<=[A-Za-z])(?:\s*(?:→|->|➜|\+)\s*)(?=[A-Za-z])", "、", s)
    s = re.sub(r"(?<=[。！？!?，、；])\s+|\s+(?=[。！？!?，、；])", "", s)
    s = re.sub(r"[\r\n]+", "，", s)
    s = re.sub(r"([。！？!?，、；])\1+", r"\1", s)
    if not phonetic:
        return s
    # 不拆英文单词、英雄英文名或 ID。原生标注以外的文本才进入此函数。
    s = _KEY.sub(_key, s)
    s = _ACRONYM.sub(lambda m: "<" + m[0] + "|" + " . ".join(_LETTERS[c] for c in m[0]) + ">", s)
    for old, spoken in _POLYPHONES:
        s = s.replace(old, spoken)
    return s


def prepare(text: str, *, phonetic: bool = True) -> str:
    """对朗读副本规范化。保留已有读音标记，纯文本模式只保留字面内容。"""
    if not re.search(r"[\u3400-\u9fff]", text or "") and re.search(r"[a-z]{3}", text or ""):
        return re.sub(r"\s+", " ", (text or "").strip())  # 纯英文台词交给引擎自己读
    parts = _TAG.split((text or "").strip())
    for i in range(len(parts)):
        if i % 2:
            if not phonetic:
                parts[i] = parts[i][1:].split("|", 1)[0]
        else:
            parts[i] = _segment(parts[i], phonetic)
    return "".join(parts)
