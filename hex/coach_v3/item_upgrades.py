"""由当前版本物品表识别自动进化装备。每次只依据当前背包，不记录永久购买状态。"""
import re

_SHORT = {"大天使": "大天使之杖", "炽天使": "炽天使之拥", "凛冬": "凛冬之临",
          "魔宗利刃": "魔宗", "女神泪": "女神之泪"}


def upgrade_pairs(data):
    """只有描述明确写出升级且终形存在、不可直接购买的物品才建立关系。"""
    pairs = {}
    for item in data.items.values():
        if not item.get("buy"):
            continue
        match = re.search(r"(?:转变为|变形为)【?([^】。，；\s]+)", item.get("d", ""))
        if not match:
            continue
        target = match[1]
        if any(not data.items[i].get("buy") for i in data.item_names.get(target, ())):
            pairs[target] = item["n"]
    return pairs


def _name(data, name):
    text = str(name or "").strip()
    if text in data.items:
        return data.items[text]["n"]
    text = re.sub(r"[（(].*?[)）]|[【】《》「」\s]", "", text)
    return _SHORT.get(text, text)


def purchase_id(data, name, alt=False):
    """魔切等终形归到可在商店买的原件，价格仍按本局系列查询。"""
    label = _name(data, name)
    iid = data.find_item(label, alt)
    if not iid:
        return ""
    original = data.upgrades.get(data.items[iid]["n"])
    return data.find_item(original, alt) if original else iid


def _inventory(data, state):
    items = ((state or {}).get("me") or {}).get("items") or []
    return {_name(data, x.get("id")) if str(x.get("id")) in data.items else _name(data, x.get("n"))
            for x in items}


def _routes(data, have):
    return [(base, final) for final, base in getattr(data, "upgrades", {}).items() if base in have or final in have]


def pending_ids(data, state, names):
    """按顺序过滤已拥有和不可购买项。配件只抵价，不视为买齐了成装。"""
    alt = (state or {}).get("alt_items", False)
    have = _inventory(data, state)
    for base, _ in _routes(data, have):
        have.add(base)
        if "女神之泪" in _part_names(data, base, alt):
            have.add("女神之泪")
    boots = any("Boots" in data.items[i].get("tags", ()) and data.items[i].get("t", 0) > 500
                for name in have for i in data.item_names.get(name, ()))
    for name in names or ():
        iid = purchase_id(data, name, alt)
        if not iid:
            continue
        it = data.items[iid]
        if it["n"] in have or not it["buy"] or it["t"] <= 0:
            continue
        if boots and "Boots" in it["tags"] and it["t"] > 500:
            continue
        have.add(it["n"])
        yield iid


def pending_items(data, state, names):
    return [data.items[i]["n"] for i in pending_ids(data, state, names)]


def _part_names(data, name, alt):
    iid = data.find_item(name, alt)
    return {data.items[i]["n"] for i in data.items.get(iid, {}).get("f", ()) if i in data.items}


def route_hint(data, state):
    have = _inventory(data, state)
    lines = [f"{base}已升为{final}" if final in have else f"已有{base}，会自动升为{final}"
             for base, final in _routes(data, have)]
    return "；".join(lines) + "。这些装备都不必再买，勿写进语音或购买清单。" if lines else ""


_SKIP = re.compile(r"不用|不必|无需|不需要|(?<!特)别(?!忘)|不要|不再|不建议|不推荐|不买|不出|不该|没必要|无须|避免|停止|跳过|放弃|卖掉|卖了|不值得|不考虑|先不|不能再|"
                   r"已(?:经)?(?:有|出|做|买(?!得起)|合成)|刚买|刚出|之前|此前|上局|上次|刚才|当时|先前|回顾|回看|上一局|旧版|本来|对面|敌人|敌方|对方|队友")
_ACTION = re.compile(r"(?:买(?:入|下|个|到|上)?|购买|出(?:个)?|补(?:上|个|出|齐)?|合成|做(?:出|个)?|凑(?:出|个)|推荐|选择|优先|首选|"
                     r"第一件|第二件|第三件|下一件|下件|下个大件|换成|换上|攒钱(?:买)?|钱够|钱够了买)"
                     r"(?:先|再|就|选|是|要|直接|把|一[件把个]|[件把个]|[：:→])*$")
_AFTER = re.compile(r"^(?:已(?:经)?)?(?:的?钱攒?够|够钱|还?差\d+(?=金币|块|金|$)|买得起|"
                    r"(?:先|直接|记得|赶紧|再|可以|就|优先)*(?:买[好上]|补[齐上]|做出来|合出来|买下来|"
                    r"(?:出|买|补|做|购买)[了呀吧哦啦喵～]*$))")


def obsolete_purchase(data, state, text):
    """只拦截对已完成路线的肯定购买建议。允许讨论装备效果、升级、回顾和否定句。"""
    if not state or not text:
        return False
    have = _inventory(data, state)
    routes = _routes(data, have)
    if not routes:
        return False
    labels = {n for route in routes for n in route}
    if any("女神之泪" in _part_names(data, base, state.get("alt_items", False)) for base, _ in routes):
        labels.add("女神之泪")
    labels.update(k for k, v in _SHORT.items() if v in labels)
    pattern = "|".join(re.escape(n) for n in sorted(labels, key=len, reverse=True))
    line = re.sub(r"[\s*【】《》「」“”‘’]", "", str(text))
    for clause in re.split(r"[，,。！!？?；;]|但是|不过|然后|改为", line):
        if _SKIP.search(clause):
            continue
        for match in re.finditer(pattern, clause):
            before, after = clause[:match.start()], clause[match.end():]
            if re.match(r"^(?:以后|之后|后|时|的(?:时候|那波|思路|理由|原因)|已(?:经)?(?:升级|变|叠))", after):
                continue
            if _ACTION.search(before) or _AFTER.search(after):
                return True
    return False
