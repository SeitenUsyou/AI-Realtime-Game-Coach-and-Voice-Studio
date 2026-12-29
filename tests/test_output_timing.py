"""Invented matches only. No connection to the game, a model or a sound card."""
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from run import Handler, Studio
from studio import live, lol, session, sim, tracker


class PageOutput(unittest.TestCase):
    def test_cancelling_an_audio_response_does_not_start_an_error_response(self):
        # Aborting a fetch can close the connection before even the headers get through.
        for stage in ("end_headers", "write"):
            for error in (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                with self.subTest(stage=stage, error=error):
                    channel = Mock()
                    target = channel.end_headers if stage == "end_headers" else channel.wfile.write
                    target.side_effect = error()
                    Handler.send_data(channel, 200, b"audio", "audio/wav")
                    channel.send_response.assert_called_once_with(200)
                    if stage == "end_headers":
                        channel.wfile.write.assert_not_called()

    def test_unrelated_write_errors_are_not_swallowed(self):
        channel = Mock()
        channel.wfile.write.side_effect = OSError("unexpected")
        with self.assertRaisesRegex(OSError, "unexpected"):
            Handler.send_data(channel, 200, b"test")

    @unittest.skipUnless(shutil.which("node"), "Optional JavaScript tests require Node.js")
    def test_output_helper(self):
        subprocess.run([shutil.which("node"), str(Path(__file__).with_name("output.js"))], check=True, timeout=15)


class Timing(unittest.TestCase):
    def setUp(self):
        self.app = Studio(Path(__file__).resolve().parents[1], model="test")
        self.source = self.app.match
        # Tests advance the polling thread one snapshot at a time.
        worker = patch.object(session.threading.Thread, "start")
        worker.start()
        self.addCleanup(worker.stop)
        clock = patch.object(session.time, "monotonic", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.now = 100
        self.poll()

    def poll(self, step=0):
        with patch.object(lol, "fetch", return_value=(sim.snapshot(step), True)):
            self.source.tick()

    def test_remaining_time_never_restarts_on_page_refresh(self):
        first = self.source.view("en")
        self.assertEqual(first["speak_for"], session.SPEAK)
        self.assertTrue(first["announce"])
        self.now += session.SPEAK - .5
        self.poll()
        second = self.source.view("zh")
        self.assertAlmostEqual(second["speak_for"], .5)
        self.assertFalse(second["announce"])
        self.now += .5
        self.assertEqual(self.source.view("en")["speak_for"], 0)
        self.assertFalse(self.app.api("cue-check", first)["current"])

    def test_stale_or_failed_stream_holds_scoreboard_without_voice(self):
        first = self.source.view("zh")
        self.assertTrue(self.app.api("cue-check", first)["current"])
        with patch.object(lol, "fetch", side_effect=lol.NoGame("busy")):
            self.source.tick()
        self.assertTrue(self.source.view("zh")["playing"])
        self.assertFalse(self.app.api("cue-check", first)["current"])
        self.assertEqual(self.source.view("zh")["speak_for"], 0)
        self.poll()
        self.now += 4
        self.assertFalse(self.app.api("cue-check", first)["current"])

    def test_frame_no_longer_matches_after_healing_or_clock_reset(self):
        frame = session.brief(self.source)
        self.assertNotIn("match_id", frame)
        self.assertFalse(live.still_current(dict(frame,hp=29),dict(frame,hp=31)))
        self.assertFalse(live.still_current(frame,dict(frame,allies_alive=frame["allies_alive"]+1)))
        self.assertFalse(live.still_current(frame,dict(frame,gold=frame["gold"]-600)))
        self.assertTrue(live.still_current(frame,frame))

    def test_equal_clock_different_match_never_replays(self):
        first = self.source.view("zh")
        self.source.tracker = tracker.Tracker()
        self.poll()
        second = self.source.view("en")
        self.assertEqual(first["id"], second["id"])
        self.assertNotEqual(first["match_id"], second["match_id"])
        self.assertFalse(self.app.api("cue-check", first)["current"])
        self.assertTrue(self.app.api("cue-check", second)["current"])
        self.assertFalse(self.app.api("cue-check", {})["current"])

    def test_ai_cannot_consume_a_new_cue_during_inference(self):
        self.source.view("zh")
        def advance(*_):
            self.source.tracker.cue_id += 1
            self.source.tracker.cue["id"] += 1
            return "Test", "Reason", "calm"
        with patch.object(live, "local_ai", side_effect=advance):
            with self.assertRaises(ValueError):
                self.app.api("live", dict(mode="lol", ai=True))
        self.assertTrue(self.source.view("zh")["announce"])

    def test_checking_a_reply_does_not_announce_it_twice(self):
        first = self.source.view("zh")
        self.assertTrue(self.app.api("cue-check", first)["current"])
        self.assertFalse(self.source.view("zh")["announce"])

    def test_ai_wait_counts_toward_speech_expiry(self):
        def too_late(*_):
            self.now += session.SPEAK
            self.poll()
            return "Test", "Reason", "calm"
        with patch.object(live, "local_ai", side_effect=too_late):
            with self.assertRaises(ValueError):
                self.app.api("live", dict(mode="lol", ai=True))

    def test_ai_start_token_bound_to_current_answer_state_and_deadline(self):
        with patch.object(live, "local_ai", return_value=("Test", "Reason", "calm")):
            one = self.app.api("live", dict(mode="lol", ai=True))
            two = self.app.api("live", dict(mode="lol", ai=True))
            self.assertFalse(self.source.can_start(one))
            self.assertTrue(self.source.can_start(two))
            self.source.tracker.last["gold"] += 900
            third = self.app.api("live", dict(mode="lol", ai=True))
            self.source.tracker.last["gold"] -= 900
            self.assertFalse(self.source.can_start(third))
            current = self.app.api("live", dict(mode="lol", ai=True))
        self.now += session.SPEAK
        self.poll()
        self.assertFalse(self.source.can_start(current))

    def test_no_manual_ai_override_for_a_regular_or_conditional_cue(self):
        frame = self.source.view("en")
        self.assertFalse(self.source.can_start(dict(frame, key="ai")))
        self.assertFalse(self.source.can_start(dict(frame, key="made_up")))

    def test_ai_accepted_against_same_snapshot(self):
        with patch.object(live, "local_ai", return_value=("Test", "Reason", "calm")):
            reply = self.app.api("live", dict(mode="lol", ai=True))
        self.assertTrue(self.app.api("cue-check", reply)["current"])
        self.assertEqual(reply["key"], "ai")
        self.assertTrue(reply["announce"])


class Withdraw(unittest.TestCase):
    def test_changed_counts_do_not_replay_while_advantage_or_skill_remains(self):
        # Three down changing to two is still an opportunity but the old number is wrong.
        state = dict(lol.parse(sim.snapshot(0)), t=120, events=[], gold=100, hp=95,
                     unspent=0, dead=False, level=3, allies=[5,5], enemies=[5,5])
        for key, start, end in [
            ("numbers_up", dict(enemies=[2,5],shop_when_dead=False), dict(enemies=[3,5])),
            ("numbers_up_bridge", dict(enemies=[2,5],shop_when_dead=True), dict(enemies=[3,5])),
            ("numbers_down", dict(allies=[2,5]), dict(allies=[3,5])),
            ("skill_point", dict(unspent=2), dict(unspent=1)),
            ("ultimate", dict(level=6,unspent=1,ranks={"R":0}), dict(level=7)),
            ("gold", dict(gold=4000,shop_when_dead=False), dict(gold=3200)),
        ]:
            with self.subTest(cue=key):
                coach = tracker.Tracker()
                first = dict(state, **start)
                coach.feed(first)
                when = 129 if key == "skill_point" else 121
                coach.feed(dict(first, t=when))
                self.assertEqual(coach.cue["key"], key)
                coach.feed({**first, **end, "t": when + 1})
                self.assertIsNone(coach.cue)

    def test_small_passive_gold_gain_does_not_interrupt_audio(self):
        state = dict(lol.parse(sim.snapshot(0)), t=120, events=[], gold=3100, hp=95,
                     unspent=0, dead=False, shop_when_dead=False)
        coach = tracker.Tracker()
        coach.feed(state)
        cue = coach.cue
        self.assertEqual(cue["key"], "gold")
        coach.feed(dict(state,t=121,gold=3102))
        self.assertIs(coach.cue, cue)

    def test_the_reason_for_the_cue_must_still_exist(self):
        state = dict(lol.parse(sim.snapshot(0)), t=120, events=[], gold=100, hp=95, unspent=0, dead=False)
        for key, start, end in [
            ("low_hp", dict(hp=12), dict(hp=90)),
            ("gold", dict(gold=3500,shop_when_dead=False), dict(gold=300)),
            ("ultimate", dict(level=6,unspent=1,ranks={"R":0}), dict(level=6,unspent=0,ranks={"R":1})),
            ("numbers_down", dict(allies=[2,5],enemies=[5,5]), dict(allies=[5,5],enemies=[5,5])),
        ]:
            with self.subTest(cue=key):
                coach = tracker.Tracker()
                coach.feed(dict(state, **start))
                self.assertEqual(coach.cue["key"], key)
                coach.feed(dict(state, t=121, **end))
                self.assertIsNone(coach.cue)

    def test_respawn_drops_death_line_even_while_other_cues_on_cooldown(self):
        coach = tracker.Tracker()
        state = dict(lol.parse(sim.snapshot(0)), t=120, events=[], gold=100, hp=95, unspent=0, dead=False)
        coach.feed(state)
        coach.feed(dict(state, t=121, dead=True, hp=0, d=1))
        self.assertEqual(coach.cue["key"], "death")
        coach.feed(dict(state, t=122, d=1))
        self.assertFalse(coach.cue and coach.cue["key"].startswith("death"))
        self.assertFalse(any(row[0].startswith("death") for row in coach.waiting))
