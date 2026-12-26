"""The material tool: files, limits and states. No model, no PyTorch and no network needed."""
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import run
from studio import cues, i18n, prep, setup_prep, voice

WORKER = '''
import argparse, json, pathlib, sys, time
p = argparse.ArgumentParser()
for name in ("folder", "models", "start", "seconds"): p.add_argument("--" + name)
for name in ("music", "echo"): p.add_argument("--" + name, action="store_true")
a = p.parse_args(); folder = pathlib.Path(a.folder)
say = lambda **row: print(json.dumps(row), flush=True)
order = (folder / "source").read_bytes()
if order == b"broken": say(error="no_audio"); sys.exit(2)
if order == b"crash": raise RuntimeError("boom")
say(step="loaded"); say(step="music", done=1, total=2, gpu=False)
if order == b"slow": time.sleep(30)
(folder / "options").write_text(json.dumps([a.start, a.seconds, a.music, a.echo]))
(folder / "clip-01.wav").write_bytes(b"clean"); (folder / "clip-01-original.wav").write_bytes(b"raw"); (folder / "voice.wav").write_bytes(b"all")
say(step="done", clips=[dict(id=1, at=0.5, seconds=6.0, removed=-3.0)], seconds=12.0, cropped=False)
'''


class PrepTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.studio = run.Studio(self.root)
        self.tool = self.studio.prep
        self.tool.worker = self.root / "worker.py"
        self.tool.worker.write_text(WORKER, "utf8")
        spec = dict(url="x", size=3, digest=setup_prep.sha256(b"abc").hexdigest())
        change = patch.object(setup_prep, "MODELS", {"vocals.ckpt": spec, "dry.ckpt": spec})
        change.start()
        self.addCleanup(change.stop)
        self.addCleanup(self.tool.stop)

    def set_up_runtime(self):
        base = setup_prep.folder(self.root)
        (base / "models").mkdir(parents=True)
        for name in setup_prep.MODELS:
            (base / "models" / name).write_bytes(b"abc")
        (base / "ready.json").write_text(json.dumps(dict(python=sys.executable, site=None)), "utf8")

    def ask(self, action, **body):
        return self.studio.api("prep-" + action, body)

    def process(self, raw, **options):
        self.tool.upload(BytesIO(raw), len(raw))
        self.ask("start", **options)
        return self.wait()

    def wait(self):
        for _ in range(200):
            state = self.ask("state", lang="en")
            if state["phase"] not in ("working", "installing"):
                return state
            time.sleep(.05)
        self.fail("still busy")

    def test_nothing_runs_before_the_tool_is_installed(self):
        self.assertFalse(self.ask("state")["installed"])
        with self.assertRaisesRegex(ValueError, "请先安装素材工具"):
            self.tool.upload(BytesIO(b"x"), 1)
        self.set_up_runtime()
        self.assertTrue(self.ask("state")["installed"])
        (setup_prep.folder(self.root) / "models" / "dry.ckpt").write_bytes(b"ab")
        self.assertFalse(self.ask("state")["installed"], "a half downloaded model does not count")

    def test_from_file_to_character(self):
        self.set_up_runtime()
        state = self.process(b"sound", **{"from": "0:10", "to": "1:10", "echo": False})
        self.assertEqual((state["phase"], state["clips"][0]["id"]), ("done", 1))
        self.assertEqual(json.loads((self.tool.folder / "options").read_text()), ["10.0", "60.0", True, False])
        self.assertFalse((self.tool.folder / "source").exists(), "the copy of the material is deleted after reading")
        self.assertEqual(self.ask("clip", id=1)[0], b"clean")
        self.assertEqual(self.ask("clip", id=1, original=True)[0], b"raw")
        self.assertEqual(self.ask("voice")[0], b"all")

        self.assertEqual(self.ask("save", id=1, name="Luna", slot="A")["voice"], "luna/A")
        self.assertIn("luna/A", voice.voices(self.root))
        (self.root / "voices/luna/A.wav").write_bytes(b"older")
        self.assertEqual(self.ask("save", id=1, name="luna", slot="A"), dict(exists=True))
        self.assertEqual((self.root / "voices/luna/A.wav").read_bytes(), b"older")
        self.ask("save", id=1, name="luna", slot="A", replace=True)
        self.assertEqual((self.root / "voices/luna/A.wav").read_bytes(), b"clean")
        names = [self.ask("save", id=1, name="luna", slot="gentle")["file"] for _ in range(2)]
        self.assertEqual(names, ["emo_clips/luna/gentle.wav", "emo_clips/luna/gentle_2.wav"])

        self.ask("clear")
        self.assertFalse(self.tool.folder.exists())
        with self.assertRaises(ValueError):
            self.ask("clip", id=1)

    def test_names_cannot_leave_the_voice_folder(self):
        self.set_up_runtime()
        self.process(b"sound")
        for change in (dict(name="../x"), dict(name=""), dict(name="a/b"), dict(name="con"), dict(slot="../A"), dict(slot="D"),
                       dict(slot=None), dict(id=2), dict(id="1"), dict(id=True)):
            with self.assertRaises(ValueError, msg=change):
                self.ask("save", **{**dict(id=1, name="luna", slot="A"), **change})
        self.assertFalse((self.root / "voices").exists())

    def test_problems_are_explained(self):
        self.set_up_runtime()
        with patch("builtins.print"):
            self.assertEqual(self.process(b"broken")["error"], "This video has no sound")
            self.assertIn("stopped unexpectedly", self.process(b"crash")["error"])
        for text in (*prep.PROBLEMS.values(), prep.CRASH):
            self.assertIn(text, i18n.ERRORS)
        reported = set(re.findall(r'Problem\("(\w+)"\)', Path(prep.__file__).with_name("prep_worker.py").read_text("utf8")))
        self.assertEqual(reported, set(prep.PROBLEMS))

    def test_stop_and_one_at_a_time(self):
        self.set_up_runtime()
        self.tool.upload(BytesIO(b"slow"), 4)
        self.ask("start")
        with self.assertRaisesRegex(ValueError, "请先停止"):
            self.tool.upload(BytesIO(b"x"), 1)
        with self.assertRaisesRegex(ValueError, "请先停止"):
            self.ask("start")
        for _ in range(100):
            if self.ask("state")["step"] == "music":
                break
            time.sleep(.05)
        self.ask("stop")
        self.assertEqual(self.wait()["phase"], "idle")
        self.assertFalse(self.tool.folder.exists())

    def test_times(self):
        self.assertEqual([prep.seconds(x) for x in ("", None, "65", "1:05", "1：05", "1:02:03", "2.5")], [0, 0, 65, 65, 65, 3723, 2.5])
        for wrong in ("abc", "1:75", "-3", "1:2:3:4"):
            with self.assertRaises(ValueError):
                prep.seconds(wrong)
        self.set_up_runtime()
        self.tool.upload(BytesIO(b"sound"), 5)
        with self.assertRaises(ValueError):
            self.ask("start", **{"from": "10", "to": "11"})

    def test_upload_over_http(self):
        self.set_up_runtime()
        http = run.server(self.studio, 0)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)

        def post(body, **change):
            client = HTTPConnection("127.0.0.1", http.server_port, timeout=5)
            head = {"X-Studio": http.token, "Content-Type": "application/octet-stream", **change}
            client.request("POST", "/api/material", body, {k: v for k, v in head.items() if v})
            answer = client.getresponse()
            result = answer.status, json.loads(answer.read())
            client.close()
            return result

        big = bytes(range(256)) * 9000
        self.assertEqual(post(big), (200, dict(ok=True)))
        self.assertEqual((self.tool.folder / "source").read_bytes(), big)
        self.assertEqual(post(b"x", **{"X-Studio": "wrong"})[0], 403)
        self.assertEqual(post(b"x", **{"Content-Type": "text/plain"})[0], 403)
        self.assertEqual(post(b"x", Origin="https://example.com")[0], 403)
        self.assertEqual(post(b"", **{"X-Lang": "en"})[0], 400)


class RuntimeTests(unittest.TestCase):
    def test_download_resumes_and_uses_the_mirror(self):
        spec = dict(url="a/b", size=6, digest=setup_prep.sha256(b"abcdef").hexdigest())
        asked = []

        class Answer(BytesIO):
            status = 206

        def reply(request, timeout):
            asked.append((request.full_url, request.get_header("Range")))
            if len(asked) == 1:
                raise OSError("blocked")
            return Answer(b"def")

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "x.ckpt"
            path.with_suffix(".part").write_bytes(b"abc")
            with patch.object(setup_prep.urllib.request, "urlopen", reply):
                setup_prep.download(spec, path)
            self.assertEqual(path.read_bytes(), b"abcdef")
            self.assertEqual(asked, [(host + "a/b", "bytes=3-") for host in setup_prep.HOSTS])
            path.unlink()
            path.with_suffix(".part").write_bytes(b"abcdeX")
            with patch.object(setup_prep.urllib.request, "urlopen", side_effect=OSError("offline")), self.assertRaises((ValueError, OSError)):
                setup_prep.download(spec, path)
            self.assertFalse(path.exists() or path.with_suffix(".part").exists(), "a wrong file is never kept")

    def test_pytorch_build_fits_the_card(self):
        for line, build in (("8.9, 591.44", "cu130"), ("12.0, 595.10", "cu130"), ("6.1, 591.44", "cu126"), ("8.6, 566.36", "cu126"),
                            ("12.0, 572.16", "cpu"), ("8.6, 531.20", "cpu"), ("", "cpu"), ("N/A, 566", "cpu")):
            with patch.dict(setup_prep.os.environ, SystemRoot="C:/Windows"), \
                    patch.object(setup_prep.subprocess, "run", return_value=type("Done", (), dict(stdout=line))):
                self.assertEqual(setup_prep.graphics(), build, line)

    def test_models_are_pinned(self):
        for spec in setup_prep.MODELS.values():
            self.assertRegex(spec["url"], r"^[\w-]+/[\w-]+/resolve/[0-9a-f]{40}/")
            self.assertRegex(spec["digest"], "^[0-9a-f]{64}$")
        self.assertTrue(all(host.startswith("https://") for host in setup_prep.HOSTS))


try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipUnless(np, "NumPy is only part of the optional runtime")
class CuttingTests(unittest.TestCase):
    def speech(self, *parts):
        from studio import prep_worker as worker
        noise = np.random.default_rng(1)
        return np.concatenate([noise.normal(0, .1 if talk else 1e-5, int(length * worker.RATE)) for length, talk in parts]).astype(np.float32)

    def test_takes(self):
        from studio import prep_worker as worker
        level = worker.loudness(self.speech((.5, 0), (4, 1), (.5, 0), (3, 1), (2, 0), (6, 1), (5, 0), (1, 1), (5, 0), (25, 1)))
        takes = worker.pieces(level)
        lengths = [sum(b - a for a, b in take) / 100 for take in takes]
        self.assertTrue(all(3 <= x <= 10.1 for x in lengths), lengths)
        self.assertAlmostEqual(takes[0][0][0] / 100, .5, delta=.05)
        self.assertGreater(sum(lengths), 34)

    def test_files(self):
        from studio import prep_worker as worker
        voice_ = np.stack([self.speech((.5, 0), (5, 1), (4, 0), (4, 1), (.5, 0))] * 2)
        with tempfile.TemporaryDirectory() as temp:
            rows = worker.cut(voice_, voice_ + .02, Path(temp), start=60)
            self.assertEqual([row["id"] for row in rows], [1, 2])
            self.assertAlmostEqual(min(row["at"] for row in rows), 60.5, delta=.1)
            for name in ("clip-01.wav", "clip-01-original.wav", "clip-02.wav", "voice.wav"):
                with worker.wave.open(str(Path(temp) / name)) as wav:
                    self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, worker.RATE))
                    sound = np.frombuffer(wav.readframes(wav.getnframes()), "<i2")
                    self.assertLess(np.abs(sound).max(), 32700)


if __name__ == "__main__":
    unittest.main()
