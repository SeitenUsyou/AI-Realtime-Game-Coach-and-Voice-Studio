"""Read-only adapter for Riot's Live Client Data API on this computer.

The League of Legends game process serves https://127.0.0.1:2999 while a match is running.
This module sends plain GET requests to that documented endpoint and nothing else. It never
reads game memory, captures the screen, touches the League client login or sends input.

`parse` drops every player name. What leaves this module describes champions, never people.
"""
import http.client
import json
from pathlib import Path
import re
import ssl
from urllib.parse import urlsplit

DEFAULT_URL = "https://127.0.0.1:2999"
PATH = "/liveclientdata/allgamedata"
ROOT_CA = Path(__file__).with_name("riotgames.pem")  # Published by Riot at static.developer.riotgames.com
LIMIT = 4_000_000
NO_RECALL = frozenset({"ARAM", "KIWI"})  # The shop opens only while dead
# Champions whose ranks do not follow level minus points spent, so point reminders would be wrong
ODD_RANKS = frozenset({"Aphelios", "Elise", "Jayce", "Nidalee", "Karma", "Udyr", "Hwei"})


class NoGame(ValueError):
    """The endpoint is closed because no match is running."""


class NotPlaying(ValueError):
    """A match is open but the local user is watching it or using an unsupported mode."""


def endpoint(url):
    """Accept loopback addresses only, so a setting can never redirect requests elsewhere."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname not in ("127.0.0.1", "localhost") or not parts.port:
        raise ValueError("Use a loopback address such as " + DEFAULT_URL)
    return parts.scheme, "127.0.0.1", parts.port


def _context(verified):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False  # The game certificate does not name 127.0.0.1
    if verified:
        context.load_verify_locations(ROOT_CA)
    else:
        context.verify_mode = ssl.CERT_NONE
    return context


def _get(scheme, host, port, verified, timeout):
    if scheme == "https":
        connection = http.client.HTTPSConnection(host, port, timeout=timeout, context=_context(verified))
    else:
        connection = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        connection.request("GET", PATH)
        response = connection.getresponse()
        raw = response.read(LIMIT + 1)
        return response.status, raw
    finally:
        connection.close()


def fetch(url=DEFAULT_URL, timeout=1.5):
    """Return (document, certificate_verified). Raise NoGame while no match is running."""
    scheme, host, port = endpoint(url)
    verified = scheme == "https"
    try:
        try:
            status, raw = _get(scheme, host, port, verified, timeout)
        except ssl.SSLCertVerificationError:
            # Riot documents both options. The request carries no secret and stays on this computer,
            # so continue and let the caller show that the certificate was not recognised.
            verified = False
            status, raw = _get(scheme, host, port, False, timeout)
    except (OSError, http.client.HTTPException) as exc:
        raise NoGame("No match is running") from exc
    if status != 200 or len(raw) > LIMIT:
        raise NoGame("The game is still loading")
    try:
        document = json.loads(raw)
    except ValueError as exc:
        raise NoGame("The game is still loading") from exc
    if not isinstance(document, dict) or not document.get("allPlayers"):
        raise NoGame("The game is still loading")
    return document, verified


def _num(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number == number and abs(number) < 1e9 else default


def _names(player):
    """Every spelling the API uses for one player. Used for matching, then thrown away."""
    riot = str(player.get("riotId") or "")
    game = str(player.get("riotIdGameName") or riot.split("#")[0])
    tag = str(player.get("riotIdTagLine") or "")
    full = riot or (game + "#" + tag if game and tag else "")
    return full, {n for n in (full, game, str(player.get("summonerName") or "")) if n}


def _me(active, players):
    full, spellings = _names(active)
    exact = [p for p in players if full and _names(p)[0] == full]
    loose = exact or [p for p in players if spellings & _names(p)[1]]
    return loose[0] if len(loose) == 1 else None


def _label(value):
    return re.sub(r"[^\w .'’&·-]", "", str(value or ""))[:24].strip() or "?"


def parse(document):
    """Turn one API snapshot into the fields the coach needs."""
    active = document.get("activePlayer")
    players = [p for p in document.get("allPlayers") or [] if isinstance(p, dict)]
    game = document.get("gameData") or {}
    mode = str(game.get("gameMode") or "").upper()
    if not isinstance(active, dict) or mode == "TFT":
        raise NotPlaying("No active player in this match")
    me = _me(active, players)
    if me is None:
        raise NotPlaying("No active player in this match")
    team = me.get("team")
    owner = {}
    for player in players:
        for name in _names(player)[1]:
            # Two players can share a name. An ambiguous name must not credit the wrong team.
            owner[name] = None if name in owner and owner[name] is not player else player

    def side(name):
        player = owner.get(str(name or ""))
        if player:
            return "me" if player is me else "ally" if player.get("team") == team else "enemy"
        return ""

    events = []
    for raw in (document.get("events") or {}).get("Events") or []:
        name = str(raw.get("EventName") or "")
        event = dict(id=int(_num(raw.get("EventID"), -1)), name=name, t=_num(raw.get("EventTime")),
                     by=side(raw.get("KillerName")))
        if name == "ChampionKill":
            event["victim"] = side(raw.get("VictimName"))
            event["mine"] = event["by"] == "me" or any(side(a) == "me" for a in raw.get("Assisters") or [])
        elif name == "DragonKill" and str(raw.get("DragonType") or "").lower() == "elder":
            event["name"] = "ElderDragon"
        elif name == "Multikill":
            event["streak"] = int(_num(raw.get("KillStreak")))
        elif name == "InhibKilled":
            lost = re.match(r"Barracks_T([12])", str(raw.get("InhibKilled") or ""))
            event["lost"] = {"1": "ORDER", "2": "CHAOS"}.get(lost[1]) == team if lost else None
        elif name == "GameEnd":
            event["result"] = {"win": "胜", "lose": "负"}.get(str(raw.get("Result") or "").lower(), "未知")
        events.append(event)

    stats, scores = active.get("championStats") or {}, me.get("scores") or {}
    abilities = active.get("abilities") or {}
    raw_name = str(me.get("rawChampionName") or "").rsplit("_", 1)[-1]
    ranks = {slot: int(_num((abilities.get(slot) or {}).get("abilityLevel"))) for slot in "QWER"}
    level = int(_num(active.get("level"), 1)) or 1
    items = [dict(id=int(_num(i.get("itemID"))), slot=int(_num(i.get("slot"))), count=int(_num(i.get("count"), 1)))
             for i in me.get("items") or [] if isinstance(i, dict) and _num(i.get("itemID")) > 0]
    full = _num(stats.get("maxHealth"))
    allies = [p for p in players if p.get("team") == team]
    enemies = [p for p in players if p.get("team") != team]
    seconds = max(0, _num(game.get("gameTime")))
    kills, deaths, assists = (int(_num(scores.get(k))) for k in ("kills", "deaths", "assists"))
    return dict(
        t=seconds, clock="%02d:%02d" % divmod(int(seconds), 60), mode=mode, champ=_label(me.get("championName")),
        role=str(me.get("position") or ""), level=level, ranks=ranks,
        unspent=0 if raw_name in ODD_RANKS else max(0, min(level, 18) - sum(ranks.values())),
        hp=max(0, min(100, round(100 * _num(stats.get("currentHealth")) / full))) if full > 0 else None,
        gold=int(_num(active.get("currentGold"))), cs=int(_num(scores.get("creepScore"))),
        k=kills, d=deaths, a=assists, team_kills=sum(int(_num((p.get("scores") or {}).get("kills"))) for p in allies),
        dead=bool(me.get("isDead")), respawn=max(0, round(_num(me.get("respawnTimer")))) if me.get("isDead") else 0,
        allies=[sum(not p.get("isDead") for p in allies), len(allies)],
        enemies=[sum(not p.get("isDead") for p in enemies), len(enemies)],
        enemy_kills=sum(int(_num((p.get("scores") or {}).get("kills"))) for p in enemies),
        items=items, map=int(_num(game.get("mapNumber"))), shop_when_dead=mode in NO_RECALL, events=events)
