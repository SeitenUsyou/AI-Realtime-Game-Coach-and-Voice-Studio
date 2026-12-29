"""Follow one match, decide when a cue is worth saying and keep the numbers the review needs."""
from collections import deque
import secrets

from . import cues
from .notes import Notebook

RICH = 3000  # Gold carried at the time of death
SHORT = 25   # Seconds alive after a respawn
GAPS = {3: 4, 2: 10, 1: 22}
PACES = {"less": 2.0, "normal": 1.0, "more": .5}
FARM_MINUTES = (10, 20)


class Tracker:
    def __init__(self):
        self.reset(None)

    def reset(self, s):
        self.last = None
        self.started = s["t"] if s else 0
        # A coach that joins late must not guess what happened before it started watching.
        self.complete = not s or s["t"] < 90 or s["d"] == 0
        self.seen = {e["id"] for e in s["events"] if e["t"] < s["t"] - 5} if s else set()
        self.hp = deque(maxlen=12)
        self.said, self.waiting = {}, []
        self.last_spoken = self.last_fight = -999.0
        self.respawned = self.unspent_since = None
        self.rich = self.short = 0
        self.low = False
        self.edge = 0
        self.ultimates = set()
        self.farmed = {m for m in FARM_MINUTES if s and s["t"] > m * 60 + 30}
        self.result = next((e["result"] for e in s["events"] if e["name"] == "GameEnd"), None) if s else None
        self.cue, self.cue_id = None, getattr(self, "cue_id", 0)
        self.notes, self.match = Notebook(), secrets.token_hex(4)

    # ------------------------------------------------------------------ one snapshot per second
    def feed(self, s, habit=None, pace="normal"):
        fresh = self.last is None or s["t"] < self.last["t"] - 30 or s["champ"] != self.last["champ"]
        if fresh:
            self.reset(s)
            if s["t"] < 90:
                self._queue("start_habit" if habit in cues.HABITS else "start", s, 40, habit=habit)
        before = self.last or s
        moments = set()
        self._events(s, moments)
        if not self.result:
            self._life(before, s)
        if s["dead"] and before is not s and (not before["dead"] or s["d"] > before["d"]):
            moments.add("death")
        if any(before["level"] < n <= s["level"] for n in (6, 11, 16)):
            moments.add("level")
        self.notes.see(s, moments)
        now = self._standing(s)
        # The history keeps what we said. The live card must not keep advising it.
        if self.cue:
            key = self.cue["key"]
            active = dict(now)
            facts = self.cue["facts"]
            stale = False
            if key in ("numbers_up", "numbers_down", "numbers_up_bridge", "skill_point"):
                stale = key not in active or active[key]["n"] != facts["n"]
            elif key in ("gold", "gold_bridge"):
                stale = key not in active or s["gold"] < facts["gold"]
            elif key == "low_hp":
                stale = key not in active
            elif key == "ultimate":
                due = facts["level"]
                rank = 3 if due >= 16 else 2 if due >= 11 else 1
                stale = s["level"] != due or not s["unspent"] or s["ranks"]["R"] >= rank
            if key != "end" and (stale or before["dead"] != s["dead"] or self.result):
                self.cue = None
        self.last = s
        self._choose(s, [] if self.result else now, PACES.get(pace, 1.0))
        return self.cue

    def _queue(self, key, s, patience=14, **facts):
        self.waiting.append((key, facts, s["t"] + patience))

    def _events(self, s, moments):
        for e in s["events"]:
            if e["id"] in self.seen:
                continue
            self.seen.add(e["id"])
            name, by = e["name"], e["by"]
            if name == "ChampionKill" and (e["mine"] or e["victim"] == "me"):
                self.last_fight = max(self.last_fight, e["t"])
            elif name == "Multikill" and by == "me" and e["streak"] >= 2:
                self.waiting = [w for w in self.waiting if w[0] != "multikill"]
                self._queue("multikill", s, 8, n=e["streak"])
            elif name in cues.OBJECTIVES and by:
                side = "theirs" if by == "enemy" else "ours"
                self.notes.took(side, name)
                moments.add("objective")
                self._queue("objective_theirs" if by == "enemy" else "objective_ours", s, 20, what=name)
            elif name == "InhibKilled" and e["lost"] is not None:
                moments.add("inhibitor")
                self._queue("inhibitor_theirs" if e["lost"] else "inhibitor_ours", s, 20)
            elif name == "GameEnd":
                self.result = e["result"]
                self.waiting = []
                moments.add("end")
                self._queue("end", s, 60)

    def _life(self, before, s):
        t = s["t"]
        if s["hp"] is not None:
            self.hp.append((t, s["hp"]))
            recent = [h for at, h in self.hp if t - at <= 4]
            if not s["dead"] and max(recent) - recent[-1] >= 12:
                self.last_fight = t
        if s["dead"] and (not before["dead"] or s["d"] > before["d"]) and before is not s:
            alive = t - self.respawned if self.respawned is not None else None
            rich, short = s["gold"] >= RICH, alive is not None and alive <= SHORT
            self.rich += rich
            self.short += short
            self.notes.deaths.append(dict(t=round(t), gold=s["gold"], rich=rich, short=short, alive=max(1, round(alive)) if short else None))
            self.waiting = []
            if short:
                self._queue("death_short", s, 10, alive=max(1, round(alive)))
            else:
                self._queue("death_rich" if rich else "death", s, 10, gold=s["gold"])
            self.last_fight = -999.0
        elif before["dead"] and not s["dead"]:
            self.waiting = [w for w in self.waiting if not w[0].startswith("death")]
            self.respawned = t
            self._queue("respawn", s, 6)

    def _standing(self, s):
        """Cues that stay valid only while the situation lasts."""
        found, t = [], s["t"]
        if s["dead"]:
            self.low = False
            return found
        if s["hp"] is not None:
            if s["hp"] <= 30 and not self.low:
                self.low = True
            elif s["hp"] >= 42:
                self.low = False
            if self.low and s["hp"] <= 30:
                found.append(("low_hp", dict(hp=s["hp"])))
        edge = (s["enemies"][1] - s["enemies"][0]) - (s["allies"][1] - s["allies"][0])
        if edge >= 2:
            found.append(("numbers_up_bridge" if s["shop_when_dead"] else "numbers_up", dict(n=edge)))
        elif edge <= -2:
            found.append(("numbers_down", dict(n=-edge)))
        due = next((n for n in (16, 11, 6) if s["level"] >= n), 0)
        expected = {16: 3, 11: 2, 6: 1}.get(due, 0)
        if s["unspent"] and s["ranks"]["R"] < expected and due not in self.ultimates:
            found.append(("ultimate", dict(level=s["level"])))
        if s["unspent"]:
            self.unspent_since = t if self.unspent_since is None else self.unspent_since
            if t - self.unspent_since >= 8:
                found.append(("skill_point", dict(n=s["unspent"])))
        else:
            self.unspent_since = None
        if s["gold"] >= RICH:
            found.append(("gold_bridge" if s["shop_when_dead"] else "gold", dict(gold=s["gold"])))
        for minute in FARM_MINUTES:
            if minute not in self.farmed and s["t"] >= minute * 60:
                rate = s["cs"] / (s["t"] / 60)
                if s["mode"] != "CLASSIC" or s["role"] in ("UTILITY", "JUNGLE") or rate < 3 or s["t"] > minute * 60 + 60:
                    self.farmed.add(minute)
                else:
                    found.append(("farm", dict(minute=minute, cs=s["cs"], rate=f"{rate:.1f}")))
        return found

    def _choose(self, s, standing, pace):
        t = s["t"]
        self.waiting = [w for w in self.waiting if w[2] >= t]
        options = [(k, f, True) for k, f, _ in self.waiting] + [(k, f, False) for k, f in standing]
        fighting = t - self.last_fight <= 5
        best = None
        for key, facts, queued in options:
            priority, cooldown = cues.CUES[key][:2]
            family = "numbers_up" if key == "numbers_up_bridge" else "gold" if key == "gold_bridge" else key
            if fighting and priority < 3 and key != "multikill":
                continue
            if t - self.said.get(family, -999) < max(cooldown, 1) * pace and cooldown:
                continue
            if t - self.last_spoken < GAPS[priority] * pace and key not in ("end", "death", "death_rich", "death_short"):
                continue
            if best is None or priority > best[0]:
                best = (priority, key, facts, queued, family)
        if best is None:
            return
        _, key, facts, queued, family = best
        if queued:
            self.waiting = [w for w in self.waiting if w[0] != key]
        if key == "ultimate":
            self.ultimates.add(16 if s["level"] >= 16 else 11 if s["level"] >= 11 else 6)
            self.said["skill_point"] = t
        if key == "farm":
            self.farmed.add(facts["minute"])
        self.said[family] = self.last_spoken = t
        self.cue_id += 1
        self.cue = dict(id=self.cue_id, key=key, facts=facts, t=t, clock=s["clock"])

    # ------------------------------------------------------------------ after the match
    def facts(self):
        """Numbers for the post-match review. No names, items or opponents are kept."""
        s = self.last
        if s is None:
            return None
        share = round(100 * (s["k"] + s["a"]) / s["team_kills"]) if s["team_kills"] else 0
        out = dict(champ=s["champ"], result=self.result or "未知", kda=f"{s['k']}/{s['d']}/{s['a']}",
                   kp=min(100, share), minutes=round(s["t"] / 60), mode=s["mode"], cs=s["cs"])
        if self.complete:
            out.update(rich_deaths=min(self.rich, s["d"]), short_lives=min(self.short, s["d"]))
        return out


def render(cue, lang, habit=None):
    """Turn a stored cue into words at request time, so switching language is instant."""
    facts = dict(cue["facts"])
    if "what" in facts:
        facts["what"] = cues.objective(facts["what"], lang)
    if cue["key"] == "start_habit":
        facts["habit"] = cues.habit(facts.get("habit") or habit, lang)
    return cues.say(cue["key"], lang, **facts)
