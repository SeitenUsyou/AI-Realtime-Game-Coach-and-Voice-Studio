"""Exercise the optional adapters without installing any third-party packages."""
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave
from zipfile import ZipFile

from studio import index_server, links, setup_voice, voice


class SetupTests(unittest.TestCase):
    def test_verified_cached_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "uv.whl"
            spec = ("https://example.invalid/", setup_voice.sha256(b"abc").hexdigest())
            with patch.object(setup_voice.urllib.request, "urlopen", return_value=BytesIO(b"bad")):
                with self.assertRaises(ValueError):
                    setup_voice.fetch(spec, dest)
                self.assertFalse(dest.exists())
            dest.write_bytes(b"abc")
            with patch.object(setup_voice.urllib.request, "urlopen") as mock:
                setup_voice.fetch(spec, dest)
                mock.assert_not_called()

    def test_offline_bundle(self):
        import package_windows as kit
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            exe = dest / "AI-Game-Coach.exe"
            exe.write_bytes(b"test only")
            archive = dest / "test.zip"
            with patch.multiple(kit, DIST=dest, EXE=exe, ZIP=archive):
                kit.build()
            with ZipFile(archive) as bag:
                self.assertIn("IndexTTS 2.5", bag.read(kit.BASE + "新手指南.txt").decode("utf-8-sig"))
                html = bag.read(kit.BASE + "00-第一次用请看这里.html").decode("utf8")
                self.assertIn("接上我正在打的 LOL 对局", html)
                english = bag.read(kit.BASE + "00-English-guide.html").decode("utf8")
                self.assertIn("Connect your own match", english)
                self.assertEqual(english.count('src="data:image/jpeg;base64,'), 4)
                self.assertEqual(html.count('src="data:image/jpeg;base64,'), 4)
                self.assertNotIn('href="/guide.css"', html)
                for body, notice in ((html, "游戏窗口的原分辨率截图"), (english, "native resolution")):
                    self.assertIn(notice, body)
                    self.assertIn("01-启动海斗", body)
                    self.assertIn("05-打开工作台", body)
                self.assertEqual(kit.TASKS["01-启动海斗.cmd"], "--hex")
                self.assertEqual(kit.TASKS["05-打开工作台.cmd"], "--studio")
                for name, action in kit.TASKS.items():
                    buf = bag.read(kit.BASE + name)
                    self.assertIn(action.encode("ascii"), buf)
                    self.assertIn(b'cd /d "%~dp0"', buf)

    def test_windows_voice_ids(self):
        with patch.object(voice, "windows_voices", return_value={"win0": "Example"}):
            req, _, actual = voice.build(dict(text="测试", voice="win0"), ".")
            self.assertEqual((req["index"], actual), (0, "system"))
            with self.assertRaises(ValueError):
                voice.build(dict(text="测试", voice="win30"), ".")

    def test_reference_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            file = root / "voices/actor/A.wav"
            file.parent.mkdir(parents=True)
            file.write_bytes(b"test")
            other = root / "other.wav"
            other.write_bytes(b"test")
            args = dict(text="test", spk_audio_prompt=str(file), emo_audio_prompt=str(file))
            params, _ = index_server.parameters(root, args)
            self.assertNotIn("emo_audio_prompt", params)
            for change in (dict(spk_audio_prompt=str(other)), dict(seed=True), dict(duration_factor=0)):
                with self.assertRaises(ValueError):
                    index_server.parameters(root, {**args, **change})

    def test_loopback_adapter(self):
        class MockTTS:
            @staticmethod
            def infer(output_path, **kwargs):
                with wave.open(output_path, "wb") as stream:
                    stream.setparams((1, 2, 22050, 0, "NONE", "none"))
                    stream.writeframes(bytes(128))

        with tempfile.TemporaryDirectory() as tmp, index_server.HTTPServer(
                ("127.0.0.1", 0), index_server.Handler) as http:
            root = Path(tmp).resolve()
            file = root / "voices/actor/A.wav"
            file.parent.mkdir(parents=True)
            file.write_bytes(b"test")
            http.assets, http.model = root, MockTTS()
            port = http.server_port
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                self.assertTrue(links.online(port))
                req = voice.build(dict(text="早上好", voice="actor/A"), root)[0]
                raw = links.local(port, "/tts", req, binary=True)
                with wave.open(BytesIO(raw)) as result:
                    self.assertEqual(result.getnframes(), 64)
                client = HTTPConnection("127.0.0.1", port, timeout=3)
                client.request("GET", "/health", headers={"Origin": "https://example.invalid"})
                self.assertEqual(client.getresponse().status, 403)
                client.close()
            finally:
                http.shutdown()
                thread.join(3)
