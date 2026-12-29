"""Where a match comes from: the local game, or the scripted demo. Both use the same tracker."""
import secrets
import threading
import time

from . import cues, live, lol, sim
from .tracker import PACES, Tracker, render

SHOW = 26     # Seconds a cue stays on screen before the quiet line returns
SPEAK = 8     # A cue older than this is no longer worth saying
IDLE = 900    # Stop asking the game when no page has asked us for this long
WORDS = {
    "waiting": (("等你进入对局。", "打开英雄联盟并进入对局后会自动开始，训练模式也可以。"),
                ("Waiting for a match.", "Start a League of Legends game and the coach joins by itself. Practice Tool works too.")),
    "watching": (("这场没有正在操作的玩家。", "观战、回放和云顶之弈暂不支持。"),
                 ("No active player in this match.", "Spectating, replays and TFT are not supported.")),
}


class Demo:
    """Plays the scripted match. The page owns the clock, so pause and skip stay instant."""

    def __init__(self):
        self.lock, self.tracker, self.step = threading.Lock(), Tracker(), -1

    def view(self, step, lang, habit=None, pace="normal"):
        step %= sim.LENGTH
        with self.lock:
            if step < self.step:
                self.tracker, self.step = Tracker(), -1
            before = self.tracker.cue_id
            while self.step < step:
                self.step += 1
                self.tracker.feed(lol.parse(sim.snapshot(self.step)), habit, pace)
            out = picture(self.tracker, lang)
            name = "星弦" if lang == "zh" else out["champ"]
            out.update(phase="playing", champ=name, announce=self.tracker.cue_id != before)
            if self.tracker.result:
                out["ended"] = dict(self.tracker.facts(), champ=name, id="demo")
            return out


class Live:
    """Polls the local game once a second on its own thread, so a hidden browser tab loses nothing."""

    def __init__(self, url=lol.DEFAULT_URL):
        lol.endpoint(url)
        self.url, self.lock, self.thread = url, threading.Lock(), None
        self.tracker, self.phase, self.verified = Tracker(), "waiting", None
        self.habit, self.pace, self.asked, self.spoken = None, "normal", 0.0, 0
        self.ended, self.misses, self.closed, self.stamp = None, 0, True, 0.0
        self.received = self.reply = None

    def _fresh(self):
        return (self.phase == "playing" and self.received is not None
                and 0 <= time.monotonic() - self.received < 3)

    def _remaining(self):
        if not self._fresh() or not self.tracker.cue:
            return 0
        return max(0, min(SPEAK, SPEAK - (time.monotonic() - self.stamp)))

    def _same(self, view):
        if not self._fresh() or self.tracker.match != view.get("match_id"):
            return False
        cue, state = self.tracker.cue, self.tracker.last
        number = cue["id"] if visible(cue, state) else 0
        return number == view.get("id") and view.get("dead") is state["dead"]

    def offer_reply(self, out, frame, began):
        """Keep one short-lived AI reply tied to the snapshot it answered."""
        with self.lock:
            left = SPEAK - (time.monotonic() - began)
            if left <= 0 or not self._same(out) or not live.still_current(frame, snapshot(self.tracker.last)):
                raise ValueError("局面已经变化，本次 AI 回复已丢弃")
            token = secrets.token_hex(12)
            self.reply = token, began, frame, out["match_id"], out["id"]
            out.update(speak_for=left, ai_ticket=token)

    def can_start(self, view):
        """Read-only pre-playback check. Never consume the next cue."""
        with self.lock:
            if not self._same(view):
                return False
            if view.get("key") != "ai":
                return bool(view["id"] and self.tracker.cue["key"] == view.get("key") and self._remaining() > 0)
            if not self.reply:
                return False
            token, began, frame, match, number = self.reply
            return (token == view.get("ai_ticket") and 0 <= time.monotonic() - began < SPEAK
                    and (match, number) == (view["match_id"], view["id"])
                    and live.still_current(frame, snapshot(self.tracker.last)))

    def view(self, lang, habit=None, pace="normal"):
        with self.lock:
            self.asked, self.habit = time.monotonic(), habit
            self.pace = pace if pace in PACES else "normal"
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()
            if self.phase != "playing":
                line, why = WORDS[self.phase][lang == "en"]
                out = dict(line=line, why=why, mood="calm", clock="--:--", playing=False, announce=False)
            else:
                cue = self.tracker.cue
                new = bool(cue) and cue["id"] != self.spoken
                out = picture(self.tracker, lang)
                remaining = self._remaining() if out["id"] else 0
                out.update(match_id=self.tracker.match, speak_for=remaining, fresh=self._fresh(),
                           announce=new and remaining > 0)
                if cue and self._fresh():
                    self.spoken = cue["id"]
            return dict(out, phase=self.phase, verified=self.verified, ended=self.ended)

    def _loop(self):
        while time.monotonic() - self.asked < IDLE:
            began = time.monotonic()
            self.tick()
            time.sleep(max(.2, (1 if self.phase == "playing" else 2) - (time.monotonic() - began)))

    def tick(self):
        """One poll. Tests call this directly."""
        try:
            document, verified = lol.fetch(self.url)
            state = lol.parse(document)
        except lol.NoGame:
            with self.lock:
                self.received = None
                self.misses += 1
                if self.phase == "watching" or self.misses >= 5:
                    self._finish()
                    self.phase = "waiting"
            return
        except lol.NotPlaying:
            with self.lock:
                self.received = None
                self.phase = "watching"
            return
        except (AttributeError, KeyError, TypeError, ValueError):
            with self.lock:
                self.received = None  # Keep the scoreboard, suspend speech.
            return
        with self.lock:
            self.received = time.monotonic()
            self.misses, self.verified = 0, verified
            before, clock = self.tracker.cue_id, self.tracker.last["t"] if self.tracker.last else None
            if clock is not None and (state["t"] < clock - 30 or state["champ"] != self.tracker.last["champ"]):
                self._finish()
            if self.tracker.last is None or state["t"] < self.tracker.last["t"] - 30:
                self.closed = False
            self.tracker.feed(state, self.habit, self.pace)
            if self.tracker.cue_id != before:
                self.stamp = time.monotonic()
            self.phase = "playing"
            if self.tracker.result:
                self._finish()

    def _finish(self):
        """Keep one summary per match. Very short sessions are practice or remakes."""
        last = self.tracker.last
        if self.closed or last is None:
            return
        self.closed = True
        if last["t"] >= 180:
            self.ended = dict(self.tracker.facts(), id=f"{int(time.time())}")
        if not self.tracker.result:
            count = self.tracker.cue_id
            self.tracker = Tracker()
            self.tracker.cue_id = count


def visible(cue, state):
    return cue and (state["t"] - cue["t"] <= SHOW or cue["key"] == "end")


def picture(tracker, lang):
    """The current situation as the page shows it."""
    s, cue = tracker.last, tracker.cue
    if visible(cue, s):
        line, why, tone = render(cue, lang)
        key, number = cue["key"], cue["id"]
    else:
        line, why, tone = cues.say("idle", lang)
        key, number = "idle", 0
    share = round(100 * (s["k"] + s["a"]) / s["team_kills"]) if s["team_kills"] else 0
    return dict(id=number, key=key, line=line, why=why, mood=tone, clock=s["clock"], playing=True, champ=s["champ"],
                mode=s["mode"], level=s["level"], hp=s["hp"], gold=s["gold"], cs=s["cs"], kda=f"{s['k']}/{s['d']}/{s['a']}",
                kp=min(100, share), alive=[s["allies"], s["enemies"]], dead=s["dead"], respawn=s["respawn"])


def brief(source, expected=None):
    """Only these fields ever reach an optional local model."""
    with source.lock:
        if expected is not None and not source._same(expected):
            raise ValueError("局面已经变化，本次 AI 回复已丢弃")
        s = source.tracker.last
        if s is None:
            raise ValueError("当前没有对局")
        return snapshot(s)


def snapshot(s):
    return dict(clock=s["clock"], level=s["level"], hp=s["hp"] or 0, gold=s["gold"], dead=s["dead"],
                kda=f"{s['k']}/{s['d']}/{s['a']}", allies_alive=s["allies"][0], enemies_alive=s["enemies"][0],
                mode=s["mode"])
