import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import http.client
import wave
import os

from run import Studio, server
from studio import live, review, links, voice, moods, speech_text

BASE = Path(__file__).resolve().parents[1]
SAMPLE = json.loads((BASE / "examples/match.json").read_text("utf8"))
FRAME = json.loads((BASE / "examples/live.json").read_text("utf8"))


class MatchTest(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(list(live.keymap().values()), list("QWERDF"))
        custom = live.keymap(dict(Q="T", W="E", E="W", R="G"))
        self.assertEqual(live.remap("QWE + R，DF。F6 / KDA", live.DEFAULT_KEYS, custom), "TEW + G，DF。F6 / KDA")
        self.assertEqual(live.remap("TEW，G 4 打 2", custom, live.DEFAULT_KEYS), "QWE，R 4 打 2")
        with self.assertRaises(ValueError):
            live.keymap(dict(W="Q"))

    def test_gate(self):
        feed = live.Feed()
        self.assertTrue(feed.update(FRAME, live.DEFAULT_KEYS, "test")["announce"])
        self.assertFalse(feed.update(FRAME, live.DEFAULT_KEYS, "test")["announce"])
        self.assertTrue(feed.update(dict(FRAME, clock="00:01"), live.DEFAULT_KEYS, "test")["announce"])

    def test_situations(self):
        self.assertEqual(live.advice(dict(FRAME, hp=12))[2], "urgent")
        self.assertIn("阵亡", live.advice(dict(FRAME, hp=0))[0])
        self.assertIn("打", live.advice(dict(FRAME, enemies=4))[0])
        self.assertIn("技能", live.advice(dict(FRAME, unspent=True, combat=False))[0])

    def test_expired_reply(self):
        self.assertTrue(live.still_current(FRAME, dict(FRAME, clock="08:23")))
        self.assertFalse(live.still_current(FRAME, dict(FRAME, clock="09:23")))
        self.assertFalse(live.still_current(FRAME, dict(FRAME, enemies=4)))
        self.assertFalse(live.still_current(dict(FRAME, hp=31), dict(FRAME, hp=30)))

    def test_feed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "match.json"
            path.write_text(json.dumps({**FRAME, "other":"ignored"}))
            self.assertEqual(live.from_file(path), FRAME)
            os.utime(path, (1, 1))
            with self.assertRaises(ValueError):
                live.from_file(path)

    def test_bad_input(self):
        for bad in (dict(FRAME, hp=101), dict(FRAME, hp=True), dict(FRAME, clock="12:65")):
            with self.assertRaises(ValueError):
                live.event(bad)
        for bad in (dict(SAMPLE, kp=101), dict(SAMPLE, short_lives=6), dict(SAMPLE, kda="2,1,0")):
            with self.assertRaises(ValueError):
                review.facts(bad)

    def test_markdown_import(self):
        row = review.import_summary("# 星弦 · 团队 · 胜\n\n时长 18:03，比分 32:20，8/4/16，参团 75%\n带着 3000 金以上阵亡 0 次\n## 说过的话\nprivate")
        self.assertEqual(row, {k:v for k,v in SAMPLE.items() if k!="short_lives"})
        self.assertNotIn("private", review.prompt(row))

    def test_recap_and_privacy(self):
        self.assertEqual(review.import_summary(json.dumps({"facts": {**SAMPLE, "names":["test"]}})), SAMPLE)
        self.assertIn("25 秒", review.local_review(SAMPLE)["fix"])
        with patch.object(links, "lobby", return_value={"recap":{"facts":SAMPLE, "ai":{"voice":"[温柔] 辛苦了"}}}):
            out=Studio(BASE, bridge=True).api("recap", {})
            self.assertEqual(out["review"]["mood"], "gentle")
            self.assertNotIn("_source_keys",out)

    def test_local_ai(self):
        mock = {"message":{"content":json.dumps({"voice":"[开心] 你好","why":"已知信息"})}}
        with patch.object(links,"local",return_value=mock):
            self.assertEqual(live.local_ai(FRAME,"sample"), ("你好","已知信息","happy"))
            self.assertEqual(links.ollama(SAMPLE,"sample")["source"],"Ollama")

    def test_bridge(self):
        state=dict(cfg={"keys":{"Q":"T"}},live={"me":{"level":9},"stats":{"hp":60,"max_hp":80}},
                   voice={"line":"T 键","on":True},name="private")
        with patch.object(links,"online",return_value=True),patch.object(links,"local",return_value=state):
            out=live.bridge_view(live.keymap())
            self.assertEqual(out["hp"],75)
            self.assertEqual(out["line"],"Q 键")
            self.assertNotIn("name",out)
            with self.assertRaises(ValueError):
                links.lobby()

    def test_no_game_access_by_default(self):
        with patch.object(links,"local",side_effect=AssertionError):
            app=Studio(BASE)
            self.assertEqual(app.api("live",dict(mode="demo"))["source"], "模拟对局")
            for route in ("sync","recap","live"):
                with self.assertRaises(ValueError):
                    app.api(route,{"mode":"bridge"})


class VoiceTest(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(moods.split_tag("【自信】开局"), ("开局", "proud"))
        self.assertIn("百分之七十五",speech_text.prepare("参团率75%",phonetic=False))
        self.assertIn("杠",speech_text.prepare("2/4/14"))
        self.assertIn("<Q|",speech_text.prepare("QWER"))
        self.assertIn("<F|",speech_text.prepare("DF"))
        self.assertEqual(speech_text.prepare("QWER",phonetic=False),"QWER")

    def test_bad_requests(self):
        for opts in ({"text":"[开心]"}, {"text":"x"*601}, {"text":"test","voice":"../voice"},
                     {"text":"test","speed":1.9}, {"text":"test","strength":float("nan")}):
            with self.assertRaises(ValueError):
                voice.build(opts, BASE)

    def test_mood_fallback_and_wav(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ("voices/actor/A.wav","emo_clips/actor/sweet.wav","emo_clips/other/gentle.wav"):
                file=root/name
                file.parent.mkdir(parents=True,exist_ok=True)
                file.touch()
            data=dict(text="【温柔】辛苦了",voice="actor/A",seed=11)
            payload,tone,actual=voice.build(data,root)
            self.assertEqual((tone,actual),("gentle","sweet"))
            self.assertIn("actor",payload["emo_audio_prompt"])
            self.assertNotIn("温柔",payload["text"])
            buf=io.BytesIO()
            with wave.open(buf,"wb") as wav:
                wav.setparams((1,2,24000,0,"NONE",""))
                wav.writeframes(bytes(4800))
            with patch.object(links,"online",return_value=True),patch.object(links,"local",return_value=buf.getvalue()):
                self.assertEqual(voice.render(data,root)[0],buf.getvalue())


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.web=server(Studio(BASE),0)
        threading.Thread(target=self.web.serve_forever,daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)

    def fetch(self,path,method="GET",**headers):
        conn=http.client.HTTPConnection("127.0.0.1",self.web.server_port,timeout=3)
        conn.request(method,path,b"{}" if method=="POST" else None,headers=headers)
        res=conn.getresponse()
        body=res.read()
        conn.close()
        return res.status,body

    def test_boundaries(self):
        status,body=self.fetch("/")
        self.assertEqual(status,200)
        self.assertIn(self.web.token.encode(),body)
        self.assertEqual(self.fetch("/studio/voice.py")[0],404)
        self.assertEqual(self.fetch("/",Host="external.invalid")[0],403)
        self.assertEqual(self.fetch("/",Origin="https://external.invalid")[0],403)
        self.assertEqual(self.fetch("/api/sample","POST")[0],403)
        headers={"X-Studio":self.web.token,"Content-Type":"application/json"}
        self.assertEqual(json.loads(self.fetch("/api/sample","POST",**headers)[1]),SAMPLE)


if __name__=="__main__":
    unittest.main()
