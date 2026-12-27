"""What the gold in hand buys on the way to items the player chose.

The player picks the goals. This module only adds up prices: finished items first, then the parts of
the next one. Prices come from Riot's public Data Dragon files, downloaded when the player asks for
it and kept on this computer. They are not part of this repository.
"""
from collections import Counter
import json
from pathlib import Path
import re
import threading
import urllib.request

HOST = "https://ddragon.leagueoflegends.com"
MAPS = ("11", "12")   # Summoner's Rift, Howling Abyss
GOAL = 900            # Cheaper things are parts, potions and starter items
SLOTS = 6             # Slot 6 of the API is the trinket
CLASSIC = 770000      # Some event modes sell an older item set under these numbers

# Invented items for the scripted match. Same shape as the table built from Data Dragon.
DEMO = {
    "901": dict(zh="软布鞋", en="Cloth Shoes", total=300, base=300, parts=[], maps=["11"], goal=False),
    "902": dict(zh="学徒水晶", en="Apprentice Crystal", total=400, base=400, parts=[], maps=["11"], goal=False),
    "903": dict(zh="微光短杖", en="Glimmer Wand", total=850, base=850, parts=[], maps=["11"], goal=False),
    "904": dict(zh="护符布片", en="Charm Cloth", total=900, base=900, parts=[], maps=["11"], goal=False),
    "905": dict(zh="疾风靴", en="Gale Boots", total=1100, base=800, parts=["901"], maps=["11"], goal=True),
    "906": dict(zh="星芒法杖", en="Starlight Staff", total=2800, base=1550, parts=["903", "902"], maps=["11"], goal=True),
    "907": dict(zh="守夜披风", en="Nightwatch Cloak", total=2600, base=1300, parts=["904", "902"], maps=["11"], goal=True),
}
DEMO_GOALS = ("905", "906", "907")


def compact(zh, en):
    """Keep the few fields we need from the two language files of Data Dragon."""
    table = {}
    for key, item in en["data"].items():
        if len(key) != 4 or key not in zh["data"]:
            continue  # Longer numbers are copies for other modes
        gold, tags = item.get("gold") or {}, item.get("tags") or []
        sold = bool(gold.get("purchasable")) and item.get("inStore", True) and not item.get("hideFromAll")
        row = dict(zh=_plain(zh["data"][key]["name"]), en=_plain(item["name"]), total=int(gold.get("total", 0)),
                   base=int(gold.get("base", 0)), parts=[str(p) for p in item.get("from") or []],
                   maps=[m for m in MAPS if sold and (item.get("maps") or {}).get(m)])
        row["goal"] = (row["total"] >= GOAL and not item.get("requiredChampion")
                       and (not item.get("into") or ("Boots" in tags and bool(row["parts"]))))
        if item.get("specialRecipe"):
            row["was"] = str(item["specialRecipe"])  # Upgrades by itself, for example Manamune
        if row["maps"] or "was" in row:
            table[key] = row
    return table


def _plain(name):
    return re.sub(r"<[^>]+>", "", str(name)).strip()[:40]


def _json(path):
    with urllib.request.urlopen(HOST + path, timeout=30) as response:
        return json.loads(response.read(20_000_000))


class Catalog:
    def __init__(self, assets):
        self.path, self.lock = Path(assets).resolve() / "runtime" / "items.json", threading.Lock()
        self.version, self.items = None, {}
        try:
            saved = json.loads(self.path.read_text("utf8"))
            self.version, self.items = str(saved["version"]), dict(saved["items"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def download(self):
        """Runs only when the player presses the button."""
        with self.lock:
            try:
                version = str(_json("/api/versions.json")[0])
                if not re.fullmatch(r"[\d.]{3,20}", version):
                    raise ValueError
                if version != self.version:
                    zh, en = (_json(f"/cdn/{version}/data/{code}/item.json") for code in ("zh_CN", "en_US"))
                    items = compact(zh, en)
                    if not any(row["goal"] for row in items.values()):
                        raise ValueError
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.path.write_text(json.dumps(dict(version=version, items=items), ensure_ascii=False), "utf8")
                    self.version, self.items = version, items
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                raise ValueError("没能下载装备价格表，请检查网络后重试") from exc

    def goals(self, lang):
        """Everything the player can choose, per map."""
        return {m: sorted((dict(id=key, name=row[lang], cost=row["total"]) for key, row in self.items.items()
                           if row["goal"] and m in row["maps"]), key=lambda row: row["name"]) for m in MAPS}


def _owned(items, state):
    """The item numbers in the bag. Mode copies such as 223031 count as the normal item."""
    bag = []
    for item in state["items"]:
        key = str(item["id"])
        bag += [key if key in items else key[-4:]] * max(1, item["count"])
    return bag


def missing(items, key, bag):
    """Gold still needed for one item, and the parts in the bag it would use up."""
    left, used = Counter(bag), []

    def walk(part, top=False):
        row = items.get(part)
        if row is None:
            return 0
        if not top and left[part]:
            left[part] -= 1
            used.append(part)
            return 0
        return row["base"] + sum(map(walk, row["parts"])) if row["parts"] else row["total"]

    return walk(key, True), used


def trip(items, state, goals, lang="zh"):
    """One shopping trip with the gold in hand. None when prices for this mode are not known."""
    level = str(state["map"])
    if not items or level not in MAPS or any(CLASSIC <= item["id"] < CLASSIC + 10000 for item in state["items"]):
        return None
    bag, purse = _owned(items, state), state["gold"]
    room = SLOTS - sum(item["slot"] < SLOTS for item in state["items"])
    finished = Counter(items[key].get("was", key) if key in items else key for key in bag)
    todo, bought = [], []
    for key in goals:
        if finished[key]:
            finished[key] -= 1
        elif key in items and level in items[key]["maps"]:
            todo.append(key)

    def buy(key, goal=None):
        """Return the parts it used up, or None when gold or room is short."""
        nonlocal purse, room
        cost, used = missing(items, key, bag)
        if level not in items[key]["maps"] or cost > purse or room + len(used) < 1:
            return None
        for part in used:
            bag.remove(part)
        bag.append(key)
        purse, room = purse - cost, room + len(used) - 1
        bought.append(dict(name=items[key][lang], cost=cost, part=goal is not None))
        return used

    def parts(key, have):
        for part in sorted((p for p in items[key]["parts"] if p in items), key=lambda p: -items[p]["total"]):
            if have[part] > 0:
                have[part] -= 1
                continue
            used = buy(part, key)
            if used is None:
                parts(part, have)
            else:
                have.subtract(used)

    # Follow the player's own order: stop at the first goal that is still too expensive.
    while todo and buy(todo[0]) is not None:
        todo.pop(0)
    after = None
    if todo:
        parts(todo[0], Counter(bag))
        cost = missing(items, todo[0], bag)[0]
        after = dict(name=items[todo[0]][lang], lack=max(0, cost - purse), total=items[todo[0]]["total"], full=room < 1 and cost <= purse)
    return dict(gold=state["gold"], buy=bought, left=purse, next=after, done=not todo and not bought and bool(goals),
                when="dead_only" if state["shop_when_dead"] and not state["dead"] else "now")
