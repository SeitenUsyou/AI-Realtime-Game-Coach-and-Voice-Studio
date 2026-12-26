"""Where a match comes from: the local game, or the scripted demo. Both use the same tracker."""
import threading
import time

from . import cues, lol, sim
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
                late = time.monotonic() - self.stamp > SPEAK
                out = dict(picture(self.tracker, lang), announce=new and not late)
                if cue:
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
                self.misses += 1
                if self.phase == "watching" or self.misses >= 5:
                    self._finish()
                    self.phase = "waiting"
            return
        except lol.NotPlaying:
            with self.lock:
                self.phase = "watching"
            return
        except (AttributeError, KeyError, TypeError, ValueError):
            return  # One malformed frame. Keep the last picture and try again.
        with self.lock:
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


def picture(tracker, lang):
    """The current situation as the page shows it."""
    s, cue = tracker.last, tracker.cue
    if cue and (s["t"] - cue["t"] <= SHOW or cue["key"] == "end"):
        line, why, tone = render(cue, lang)
        key, number = cue["key"], cue["id"]
    else:
        line, why, tone = cues.say("idle", lang)
        key, number = "idle", 0
    share = round(100 * (s["k"] + s["a"]) / s["team_kills"]) if s["team_kills"] else 0
    return dict(id=number, key=key, line=line, why=why, mood=tone, clock=s["clock"], playing=True, champ=s["champ"],
                mode=s["mode"], level=s["level"], hp=s["hp"], gold=s["gold"], cs=s["cs"], kda=f"{s['k']}/{s['d']}/{s['a']}",
                kp=min(100, share), alive=[s["allies"], s["enemies"]], dead=s["dead"], respawn=s["respawn"])


def brief(source):
    """Only these fields ever reach an optional local model."""
    with source.lock:
        s = source.tracker.last
        if s is None:
            raise ValueError("当前没有对局")
        return dict(clock=s["clock"], level=s["level"], hp=s["hp"] or 0, gold=s["gold"], dead=s["dead"],
                    kda=f"{s['k']}/{s['d']}/{s['a']}", allies_alive=s["allies"][0], enemies_alive=s["enemies"][0],
                    mode=s["mode"])
