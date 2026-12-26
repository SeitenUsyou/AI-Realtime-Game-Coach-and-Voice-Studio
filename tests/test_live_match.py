"""The live League adapter, the tracker and the habit loop. Every match here is invented."""
import json
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from run import Studio
from studio import cues, i18n, lol, review, session, sim, tracker, voice

BASE = Path(__file__).resolve().parents[1]


def play(steps=range(sim.LENGTH), change=None, **options):
    """Feed the scripted match and return the tracker with every cue it chose."""
    coach, chosen = tracker.Tracker(), []
    for step in steps:
        document = sim.snapshot(step)
        if change:
            change(step, document)
        cue = coach.feed(lol.parse(document), **options)
        if cue and (not chosen or chosen[-1]["id"] != cue["id"]):
            chosen.append(cue)
    return coach, chosen


class AdapterTest(unittest.TestCase):
    def test_names_never_leave_the_parser(self):
        state = json.dumps(lol.parse(sim.snapshot(sim.LENGTH - 1)), ensure_ascii=False)
        for private in (sim.ME, sim.TAG, *sim.ALLIES[1:], *sim.ENEMIES):
            self.assertNotIn(private, state)

    def test_page_data_has_no_names(self):
        app = Studio(BASE)
        for lang in ("zh", "en"):
            view = json.dumps(app.api("live", dict(mode="demo", step=sim.LENGTH - 1, lang=lang)), ensure_ascii=False)
            for private in (sim.ME, sim.TAG, *sim.ENEMIES):
                self.assertNotIn(private, view)

    def test_state(self):
        state = lol.parse(sim.snapshot(5 * sim.SCENE))
        self.assertEqual((state["level"], state["unspent"], state["allies"], state["enemies"]), (10, 0, [5, 5], [2, 5]))
        self.assertEqual((state["k"], state["d"], state["a"], state["team_kills"]), (4, 1, 4, 13))

    def test_only_loopback(self):
        for url in ("https://example.invalid:2999", "http://192.168.1.4:2999", "file:///etc/passwd", "https://127.0.0.1"):
            with self.assertRaises(ValueError):
                lol.endpoint(url)

    def test_same_name_on_both_teams(self):
        document = sim.snapshot(6 * sim.SCENE)
        document["allPlayers"][5]["riotIdGameName"] = document["allPlayers"][5]["summonerName"] = sim.ALLIES[1]
        dragon = next(e for e in lol.parse(document)["events"] if e["name"] == "DragonKill")
        self.assertEqual(dragon["by"], "")

    def test_older_documents_without_riot_ids(self):
        document = sim.snapshot(40)
        for player in (document["activePlayer"], *document["allPlayers"]):
            for field in ("riotId", "riotIdGameName", "riotIdTagLine"):
                player.pop(field)
        document["activePlayer"]["summonerName"] = sim.ME
        self.assertEqual(lol.parse(document)["champ"], sim.ALLIES[0])

    def test_spectators_and_tft(self):
        watching, tactics = sim.snapshot(0), sim.snapshot(0)
        watching["activePlayer"] = {"error": "Spectator mode doesn't currently support this feature"}
        tactics["gameData"]["gameMode"] = "TFT"
        for document in (watching, tactics):
            with self.assertRaises(lol.NotPlaying):
                lol.parse(document)

    def test_missing_and_strange_numbers(self):
        document = sim.snapshot(0)
        document["activePlayer"]["championStats"] = {}
        document["activePlayer"]["currentGold"] = "NaN"
        state = lol.parse(document)
        self.assertEqual((state["hp"], state["gold"]), (None, 0))

    def test_champions_with_unusual_ranks(self):
        document = sim.snapshot(8)
        self.assertEqual(lol.parse(document)["unspent"], 1)
        document["allPlayers"][0]["rawChampionName"] = "game_character_displayname_Aphelios"
        self.assertEqual(lol.parse(document)["unspent"], 0)

    def test_root_certificate(self):
        loaded = lol._context(True).get_ca_certs()
        self.assertEqual(len(loaded), 1)
        self.assertIn("Riot Games", str(loaded[0]["subject"]))

    @unittest.skipUnless(shutil.which("openssl") and sys.platform != "win32", "needs the openssl command")
    def test_unknown_certificate_is_reported(self):
        with tempfile.TemporaryDirectory() as folder, sim.serve(0) as fake:
            key, cert = Path(folder) / "key.pem", Path(folder) / "cert.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=test",
                            "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            fake.socket = context.wrap_socket(fake.socket, server_side=True)
            threading.Thread(target=fake.serve_forever, daemon=True).start()
            document, verified = lol.fetch(f"https://127.0.0.1:{fake.server_port}")
            fake.shutdown()
        self.assertFalse(verified)
        self.assertEqual(lol.parse(document)["clock"], "00:20")

    def test_http_round_trip(self):
        with sim.serve(0) as fake:
            thread = threading.Thread(target=fake.serve_forever, daemon=True)
            thread.start()
            url = f"http://127.0.0.1:{fake.server_port}"
            document, verified = lol.fetch(url)
            self.assertEqual((lol.parse(document)["clock"], verified), ("00:20", False))
            fake.began -= 10 ** 6  # well past the end, whatever the resolution of the clock
            with self.assertRaises(lol.NoGame):
                lol.fetch(url)
            fake.shutdown()
        with self.assertRaises(lol.NoGame):
            lol.fetch(url, timeout=.3)


class CoachTest(unittest.TestCase):
    def test_story(self):
        coach, chosen = play()
        self.assertEqual([c["key"] for c in chosen], [
            "start", "ultimate", "low_hp", "death", "respawn", "numbers_up", "objective_ours", "gold", "death_rich",
            "respawn", "death_short", "multikill", "numbers_down", "objective_ours", "end"])
        self.assertEqual(coach.facts(), dict(champ="Astra", result="胜", kda="8/4/15", kp=62, minutes=25, mode="CLASSIC",
                                             cs=176, rich_deaths=1, short_lives=1))

    def test_each_cue_offers_a_choice(self):
        """Riot's policy: highlight decisions and offer options, never dictate."""
        for key, (_, _, tone, zh, en) in cues.CUES.items():
            with self.subTest(key):
                self.assertRegex(zh[1], "也可以|也可能|还是")
                self.assertRegex(en[1], r"\b[Oo]r\b")
                self.assertIn(tone, voice.moods.MOODS)
                self.assertEqual(*(sorted(re.findall(r"{(\w+)}", "".join(text))) for text in (zh, en)))

    def test_no_hidden_information(self):
        """No cooldown tracking, win rates or skill ratings, in any language."""
        words = " ".join(" ".join(zh + en) for *_, zh, en in cues.CUES.values()).lower()
        for term in ("cooldown", "冷却", "闪现", "flash", "win rate", "胜率", "mmr", "elo"):
            self.assertNotIn(term, words)

    def test_quiet_in_a_fight(self):
        def fight(step, document):
            document["activePlayer"]["currentGold"] = 3500.0
            document["activePlayer"]["championStats"]["currentHealth"] = 2000.0 - 300 * (step % 5)
        _, chosen = play(range(8, 16), fight)
        self.assertNotIn("gold", [c["key"] for c in chosen])

    def test_pace(self):
        counts = {}
        for pace in tracker.PACES:
            coach, base = tracker.Tracker(), lol.parse(sim.snapshot(40))
            for second in range(600):
                coach.feed(dict(base, t=400.0 + second, gold=3200, unspent=1), pace=pace)
            counts[pace] = coach.cue_id
        self.assertGreater(counts["more"], counts["normal"])
        self.assertGreater(counts["normal"], counts["less"])

    def test_joining_late_does_not_guess(self):
        facts = play(range(9 * sim.SCENE, sim.LENGTH))[0].facts()
        self.assertNotIn("rich_deaths", facts)
        self.assertNotIn("short_lives", facts)

    def test_howling_abyss_wording(self):
        def abyss(step, document):
            document["gameData"]["gameMode"] = "ARAM"
        keys = [c["key"] for c in play(change=abyss)[1]]
        self.assertIn("gold_bridge", keys)
        self.assertNotIn("gold", keys)
        self.assertNotIn("farm", keys)

    def test_words_in_both_languages(self):
        for cue in play(habit="spend")[1]:
            self.assertNotRegex("".join(tracker.render(cue, "en")[:2]), r"[\u3400-\u9fff{}]")
            self.assertNotIn("{", "".join(tracker.render(cue, "zh")[:2]))


class SessionTest(unittest.TestCase):
    def run_match(self, match, steps, **options):
        for step in steps:
            with patch.object(lol, "fetch", return_value=(sim.snapshot(step), True)):
                match.tick()

    def close(self, match):
        with patch.object(lol, "fetch", side_effect=lol.NoGame("closed")):
            for _ in range(6):
                match.tick()

    def test_two_matches(self):
        match = session.Live()
        self.assertEqual(match.phase, "waiting")
        self.run_match(match, range(sim.LENGTH))
        self.assertEqual(match.ended["result"], "胜")
        first = match.ended
        self.close(match)
        self.assertEqual((match.phase, match.ended), ("waiting", first))
        match.ended = None
        self.run_match(match, range(0, 100))
        self.close(match)
        self.assertEqual(match.ended["result"], "未知")

    def test_short_sessions_are_not_recorded(self):
        match = session.Live()
        self.run_match(match, range(0, 8))
        self.close(match)
        self.assertIsNone(match.ended)

    def test_brief_gap_keeps_the_match(self):
        match = session.Live()
        self.run_match(match, range(0, 30))
        with patch.object(lol, "fetch", side_effect=lol.NoGame("busy")):
            match.tick()
        self.assertEqual(match.phase, "playing")

    def test_each_cue_is_announced_once(self):
        match = session.Live()
        self.run_match(match, range(0, 9))
        with patch.object(session.threading.Thread, "start"):
            first, second = match.view("zh"), match.view("zh")
        self.assertTrue(first["announce"])
        self.assertFalse(second["announce"])

    def test_game_is_only_contacted_on_request(self):
        with patch.object(lol, "fetch", side_effect=AssertionError):
            app = Studio(BASE)
            app.api("status", {})
            app.api("live", dict(mode="demo", step=3))
            self.assertIsNone(app.match.thread)


class HabitTest(unittest.TestCase):
    def test_choice_follows_the_numbers(self):
        row = dict(champ="Astra", result="负", kda="2/3/4", kp=60)
        for change, key in ((dict(short_lives=1, rich_deaths=2), "regroup"), (dict(rich_deaths=1), "spend"),
                            (dict(kda="2/9/4", minutes=25), "retreat"), (dict(kda="2/9/4", minutes=20, mode="ARAM"), "follow"),
                            (dict(kp=30), "join"), ({}, "follow")):
            with self.subTest(change):
                self.assertEqual(review.local_review({**row, **change})["habit"], key)

    def test_progress(self):
        row = dict(champ="Astra", result="胜", kda="2/3/4", kp=60, rich_deaths=0)
        better = review.progress(row, dict(key="spend", value=2))
        self.assertTrue(better["better"])
        self.assertIn("2 次 → 0 次", better["text"])
        self.assertFalse(review.progress(row, dict(key="join", value=70), "en")["better"])
        self.assertIsNone(review.progress(row, dict(key="regroup", value=1)))
        self.assertIsNone(review.progress(row, dict(key="nonsense", value=1)))

    def test_english_review(self):
        app = Studio(BASE)
        out = app.api("review", dict(match=dict(champ="Astra", result="Win", kda="8/4/16", kp=75), lang="en"))
        for field in ("good", "fix", "drill", "voice", "source"):
            self.assertNotRegex(out[field], r"[\u3400-\u9fff]")
        self.assertEqual([app.api("sample", dict(lang=lang))["champ"] for lang in ("zh", "en")], ["星弦", "Astra"])

    def test_error_messages_have_english(self):
        sources = "".join(p.read_text("utf8") for p in (*(BASE / "studio").glob("*.py"), BASE / "run.py")
                          if p.name not in ("i18n.py", "setup_voice.py"))
        for message in set(re.findall(r'raise ValueError\("([^"]+)"\)', sources)):
            self.assertTrue(i18n.error(message, "en").isascii(), message)
            self.assertNotEqual(i18n.error(message, "en"), "Please check the input", message)


class SpeechTest(unittest.TestCase):
    def test_english_lines_are_left_alone(self):
        self.assertEqual(voice.speech_text.prepare("22% health left. Know your way out."), "22% health left. Know your way out.")

    def test_voice_engine_language(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "voices/actor/A.wav"
            clip.parent.mkdir(parents=True)
            clip.touch()
            for text, lang in (("Good game.", "EN"), ("辛苦了", "ZH")):
                self.assertEqual(voice.build(dict(text=text, voice="actor/A"), folder)[0]["lang"], lang)


class PageTest(unittest.TestCase):
    def test_manuals_match_the_code(self):
        subprocess.run([sys.executable, "-B", str(BASE / "tools/build_docs.py"), "--check"], check=True, cwd=BASE)

    def test_every_label_exists_in_both_languages(self):
        words = (BASE / "web/words.js").read_text("utf8")
        chinese, english = words.split("\nen: {")[0], words.split("\nen: {")[1].split("}};")[0]
        keys = [set(re.findall(r"(?:^|[ {,])(\w+):\"", part, re.M)) for part in (chinese, english)]
        self.assertEqual(keys[0], keys[1])
        page, script = ((BASE / "web" / name).read_text("utf8") for name in ("index.html", "app.js"))
        used = set(re.findall(r'data-(?:t|hint)="(\w+)"', page)) | set(re.findall(r'\bT\("(\w+)"[,)]', script))
        self.assertEqual(used - keys[0], {"src"} & used)

    def test_personal_artwork_is_optional(self):
        self.assertIsNone(Studio(BASE).banner())


if __name__ == "__main__":
    unittest.main()
