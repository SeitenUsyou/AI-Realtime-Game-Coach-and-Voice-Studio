"""A scripted match in the exact shape of Riot's Live Client Data API.

It drives the built-in demo, the tests and `python run.py --simulate`, so the coach can be
developed and checked without launching the game. Champions and players are invented.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import time

ME = "Demo Player"
TAG = "TEST"
ALLIES = ("Astra", "Boulder", "Cinder", "Dahlia", "Ember")
ENEMIES = ("Frost", "Gale", "Hollow", "Ivory", "Jade")
SCENE = 8  # Demo seconds per scene

# start clock, level, ranks QWER, hp from/to, gold, cs, K/D/A, team kills, dead allies, dead enemies, dead for, events
SCENES = (
    (20, 1, (1, 0, 0, 0), 100, 100, 0, 0, (0, 0, 0), 0, 0, 0, 0, ()),
    (412, 6, (3, 1, 1, 0), 92, 86, 640, 41, (1, 0, 1), 3, 0, 0, 0, ()),
    (505, 7, (3, 1, 2, 1), 74, 22, 980, 52, (1, 0, 2), 5, 0, 0, 0, ()),
    (513, 7, (3, 1, 2, 1), 0, 0, 1240, 53, (1, 1, 2), 5, 0, 0, 14, ()),
    (604, 9, (4, 1, 3, 1), 95, 90, 860, 68, (2, 1, 3), 8, 0, 0, 0, ()),
    (742, 10, (5, 1, 3, 1), 81, 78, 1420, 84, (4, 1, 4), 13, 0, 3, 0, ()),
    (770, 10, (5, 1, 3, 1), 88, 88, 1510, 86, (4, 1, 4), 13, 0, 0, 0, ("dragon",)),
    (905, 12, (5, 1, 4, 2), 97, 97, 3180, 109, (4, 1, 6), 17, 0, 0, 0, ()),
    (962, 12, (5, 1, 4, 2), 0, 0, 3420, 113, (4, 2, 6), 17, 1, 0, 22, ()),
    (996, 12, (5, 1, 4, 2), 58, 100, 260, 113, (4, 2, 6), 17, 0, 0, 0, ()),
    (1008, 12, (5, 1, 4, 2), 0, 0, 410, 114, (4, 3, 6), 17, 1, 0, 24, ()),
    (1130, 15, (5, 3, 5, 2), 90, 71, 1660, 131, (6, 3, 9), 24, 0, 2, 0, ("double",)),
    (1215, 15, (5, 3, 5, 2), 84, 84, 1230, 143, (6, 3, 10), 26, 3, 0, 0, ()),
    (1342, 16, (5, 3, 5, 3), 99, 99, 2140, 160, (7, 3, 13), 31, 0, 0, 0, ("baron",)),
    (1475, 17, (5, 4, 5, 3), 93, 93, 1890, 176, (8, 4, 15), 37, 0, 4, 0, ("end",)),
)
LENGTH = len(SCENES) * SCENE
# What the player carries from a scene on. Invented items, priced in shop.DEMO.
BAGS = {0: (), 1: (901,), 4: (901, 903), 9: (905, 906, 902)}


def _player(name, champion, team, level, dead=0, score=(0, 0, 0), cs=0, role=""):
    kills, deaths, assists = score
    return {
        "championName": champion, "rawChampionName": "game_character_displayname_" + champion, "isBot": False,
        "isDead": dead > 0, "respawnTimer": float(dead), "level": level, "position": role, "team": team,
        "items": [], "skinID": 0, "summonerName": name, "riotId": f"{name}#{TAG}", "riotIdGameName": name,
        "riotIdTagLine": TAG,
        "scores": {"kills": kills, "deaths": deaths, "assists": assists, "creepScore": cs, "wardScore": 0.0},
    }


def _bag(index):
    carried = BAGS[max(start for start in BAGS if start <= index)]
    return [{"canUse": False, "consumable": False, "count": 1, "displayName": f"Item {number}", "itemID": number,
             "price": 0, "rawDescription": "", "rawDisplayName": "", "slot": slot} for slot, number in enumerate(carried)]


def _events(step):
    rows = [{"EventID": 0, "EventName": "GameStart", "EventTime": 0.0}]
    for index, scene in enumerate(SCENES[:step // SCENE + 1]):
        for tag in scene[-1]:
            base = {"EventID": len(rows), "EventTime": float(scene[0])}
            rows.append({**base, **{
                "dragon": {"EventName": "DragonKill", "DragonType": "Fire", "Stolen": "False",
                           "KillerName": ALLIES[1], "Assisters": [ME]},
                "double": {"EventName": "Multikill", "KillerName": ME, "KillStreak": 2},
                "baron": {"EventName": "BaronKill", "Stolen": "False", "KillerName": ALLIES[2], "Assisters": [ME]},
                "end": {"EventName": "GameEnd", "Result": "Win"},
            }[tag]})
    return rows


def snapshot(step):
    """The document for one demo second. The clock runs in real time inside a scene and jumps between scenes."""
    step = max(0, min(int(step), LENGTH - 1))
    index, inside = divmod(step, SCENE)
    (at, level, ranks, hp_from, hp_to, gold, cs, score, team_kills, dead_allies, dead_enemies, respawn, _) = SCENES[index]
    hp = hp_from + (hp_to - hp_from) * min(1, inside / 4)
    dead = max(1, respawn - inside) if respawn else 0
    rest = max(0, team_kills - score[0])
    allies = [_player(ME, ALLIES[0], "ORDER", level, dead, score, cs, "MIDDLE")]
    allies[0]["items"] = _bag(index)
    allies += [_player(champion, champion, "ORDER", level, 20 if i < dead_allies else 0,
                       (rest if i == 0 else 0, 0, 0)) for i, champion in enumerate(ALLIES[1:])]
    enemies = [_player(champion, champion, "CHAOS", level, 20 if i < dead_enemies else 0,
                       (score[1] + index if i == 0 else 0, 0, 0))
               for i, champion in enumerate(ENEMIES)]
    return {
        "activePlayer": {
            "summonerName": f"{ME}#{TAG}", "riotId": f"{ME}#{TAG}", "riotIdGameName": ME, "riotIdTagLine": TAG,
            "level": level, "currentGold": float(gold),
            "abilities": {slot: {"abilityLevel": rank} for slot, rank in zip("QWER", ranks)},
            "championStats": {"currentHealth": hp * 20.0, "maxHealth": 2000.0, "resourceType": "MANA"},
        },
        "allPlayers": allies + enemies,
        "events": {"Events": _events(step)},
        "gameData": {"gameMode": "CLASSIC", "gameTime": float(at + inside), "mapName": "Map11", "mapNumber": 11,
                     "mapTerrain": "Default"},
    }


PARTS = {
    "/liveclientdata/allgamedata": lambda d: d,
    "/liveclientdata/activeplayer": lambda d: d["activePlayer"],
    "/liveclientdata/playerlist": lambda d: d["allPlayers"],
    "/liveclientdata/eventdata": lambda d: d["events"],
    "/liveclientdata/gamestats": lambda d: d["gameData"],
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        step = int((time.monotonic() - self.server.began) * self.server.rate)
        part = PARTS.get(self.path) if step < LENGTH else None
        raw = json.dumps(part(snapshot(step)) if part else {"errorCode": "RESOURCE_NOT_FOUND"}).encode()
        self.send_response(200 if part else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def serve(port, rate=1.0):
    """Plain HTTP on loopback. Real games use HTTPS with Riot's own certificate."""
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.began, http.rate = time.monotonic(), rate
    return http
