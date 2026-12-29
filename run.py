"""AI Realtime Game Coach and Voice Studio (AI娘). Hex Coach on Windows, portable studio with --studio."""
import argparse
import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import sys
import threading
import time
import webbrowser

from studio import cues, guide, i18n, links, live, lol, notes, prep, review, session, shop, sim, voice, __version__

HOME = Path(__file__).resolve().parent
WEB = HOME / "web"
STATIC = {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript", "words.js": "text/javascript",
          "output.js": "text/javascript", "tick.js": "text/javascript", "prep.js": "text/javascript", "notes.js": "text/javascript", "app.css": "text/css", "mark.svg": "image/svg+xml"}
BANNERS = ("banner.jpg", "banner.png", "banner.webp")


class Studio:
    def __init__(self, assets, bridge=False, feed=None, model=None, lol_url=lol.DEFAULT_URL, prep_python=None):
        self.assets, self.bridge, self.feed, self.model = assets, bridge, feed, model
        self.prep = prep.Prep(assets, prep_python)
        self.catalog, self.writer = shop.Catalog(assets), notes.Writer()
        self.coach, self.demo, self.match = live.Feed(), session.Demo(), session.Live(lol_url)

    def banner(self):
        """Personal artwork stays on this computer: put theme/banner.jpg next to the voices folder."""
        return next((p for p in (Path(self.assets) / "theme" / n for n in BANNERS) if p.is_file()), None)

    def situation(self, data, lang, keys):
        mode, model = data.get("mode"), self.model
        habit = data.get("habit") if data.get("habit") in cues.HABITS else None
        if data.get("ai") and not model:
            raise ValueError("请通过 --model 启用 Ollama 模型")
        if mode in ("demo", "lol"):
            source = self.demo if mode == "demo" else self.match

            def look():
                if mode == "demo":
                    step = review.number(data.get("step", 0), "演示进度", 99999)
                    return source.view(step, lang, habit, data.get("pace"))
                return source.view(lang, habit, data.get("pace"))

            out = look()
            if data.get("ai"):
                if not out["playing"]:
                    raise ValueError("当前没有对局")
                began = time.monotonic()
                frame = session.brief(source, out if mode == "lol" else None)
                line, why, tone = live.local_ai(frame, model, lang)
                if mode == "lol":
                    # A second view() would silently mark a newer cue as announced.
                    source.offer_reply(out, frame, began)
                out.update(line=line, why=why, mood=tone, key="ai", by="Ollama", announce=True)
            return dict(out, source=mode, **(self.extras(source, data, lang) if out["playing"] else {}))
        if mode != "feed" or not self.feed:
            raise ValueError("该来源未启用")
        frame, ai = live.from_file(self.feed), None
        if data.get("ai"):
            ai = live.local_ai(frame, model, lang)
            if not live.still_current(frame, live.from_file(self.feed)):
                raise ValueError("局面已经变化，本次 AI 回复已丢弃")
        out = self.coach.update(frame, keys, mode, ai, lang)
        return dict(out, near=[frame["allies"], frame["enemies"]], by="Ollama" if ai else None)

    def extras(self, source, data, lang):
        """What sits beside the spoken cue: the shopping line and the detailed notes."""
        demo, goals = source is self.demo, data.get("goals")
        items = shop.DEMO if demo else self.catalog.items
        goals = shop.DEMO_GOALS if demo else [str(g) for g in goals[:shop.SLOTS]] if isinstance(goals, list) else []
        with source.lock:
            state = source.tracker.last
            if state is None:
                return {}
            out = dict(map=str(state["map"]), shop=shop.trip(items, state, goals, lang))
            if data.get("notes", True):
                out["book"] = notes.fresh(source.tracker, lang, data.get("match"), data.get("since"))
        if self.model and data.get("deep") and data.get("notes", True):
            self.writer.offer(source, self.model, lang)
        return out

    def api(self, name, data):
        lang = cues.language(data.get("lang"))
        if name == "status":
            return dict(version=__version__, keys=live.DEFAULT_KEYS, winVoices=voice.windows_voices(),
                        voices=list(voice.voices(self.assets)),
                        bridge=self.bridge, connected=self.bridge and links.online(9884),
                        engine=links.online(9886) if voice.voices(self.assets) else False,
                        feed=bool(self.feed), model=self.model, windows=os.name == "nt", banner=bool(self.banner()),
                        habits={key: cues.habit(key, lang) for key in cues.HABITS})
        if name in ("items", "items-get"):
            if name == "items-get":
                self.catalog.download()
            return dict(version=self.catalog.version, goals=self.catalog.goals(lang))
        if name.startswith("prep-"):
            return self.prep.api(name[5:], data)
        keys = live.keymap(data.get("keys"))
        if name == "cue-check":
            return dict(current=self.match.can_start(data))
        if name == "live":
            if data.get("mode") == "bridge" and self.bridge:
                return live.bridge_view(keys)
            return self.situation(data, lang, keys)
        if name == "sample":
            match = json.loads((HOME/"examples"/"match.json").read_text("utf8"))
            return dict(match, champ="Astra") if lang == "en" else match
        if name == "import":
            return review.import_summary(data.get("raw"))
        if name == "review":
            match = review.facts(data.get("match"))
            if data.get("ai") and self.model:
                result = links.ollama(match, self.model, lang)
            elif data.get("ai"):
                raise ValueError("需要配置本地模型")
            else:
                result = review.local_review(match, lang)
            for field in ("good", "fix", "drill", "voice"):
                result[field] = live.remap(result[field], live.DEFAULT_KEYS, keys)
            return dict(result, facts=match, progress=review.progress(match, data.get("previous"), lang))
        if name == "recap" and self.bridge:
            result = links.from_coach()
            if "review" in result:
                src = live.keymap(result.pop("_source_keys"))
                for field in ("good", "fix", "drill", "voice"):
                    result["review"][field] = live.remap(result["review"][field], src, keys)
            return result
        if name == "sync" and self.bridge:
            selected = data.get("voice")
            if selected not in voice.voices(self.assets) or selected.split("/")[0] not in voice.KNOWN:
                raise ValueError("请选择与本机教练匹配的角色")
            return links.set_coach_voice(selected, *voice.options(data))
        if name == "render":
            return voice.render(data, self.assets, self.bridge)
        if name == "preview":
            req, tone, actual = voice.build(data, self.assets)
            return dict(line=req["text"], tone=tone, actual=actual)
        raise ValueError("未启用此操作")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never echo request bodies, queries or local file paths.

    def send_data(self, status, value, kind="application/json", extra=None):
        raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        for key, val in (extra or {}).items():
            self.send_header(key, val)
        try:
            self.end_headers()
            self.wfile.write(raw)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            # A source change can abort a pending render. Never reply twice to a closed socket.
            return

    def allowed(self):
        host = self.headers.get("Host", "")
        return (host in ("127.0.0.1:" + str(self.server.server_port), "localhost:" + str(self.server.server_port))
                and self.headers.get("Origin", "http://"+host) == "http://"+host
                and self.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin"))

    def do_GET(self):
        if not self.allowed():
            return self.send_data(403, {})
        name = self.path.partition("?")[0][1:] or "index.html"
        if name in ("guide.html", "guide.en.html"):
            return self.send_data(200, guide.render(lang="en" if "en" in name else "zh").encode(), "text/html; charset=utf-8")
        if name == "banner" and self.server.studio.banner():
            picture = self.server.studio.banner()
            return self.send_data(200, picture.read_bytes(), mimetypes.guess_type(picture.name)[0] or "image/jpeg")
        if name == "guide.css":
            return self.send_data(200, (WEB / name).read_bytes(), "text/css")
        if name in guide.IMAGES:
            return self.send_data(200, (HOME / "docs" / name).read_bytes(), "image/jpeg")
        if name not in STATIC:
            return self.send_data(404, {})
        raw = (WEB / name).read_bytes()
        if name == "index.html":
            raw = raw.replace(b"SESSION_TOKEN", self.server.token.encode())
        self.send_data(200, raw, STATIC[name])

    def do_POST(self):
        if (not self.allowed() or not self.path.startswith("/api/") or
                self.headers.get("X-Studio") != self.server.token or
                self.headers.get_content_type() != ("application/octet-stream" if self.path == "/api/material" else "application/json")):
            return self.send_data(403, {"error": "请从本机打开工作台，重启后请刷新页面"})
        lang = "zh"
        try:
            size = int(self.headers["Content-Length"])
            if self.path == "/api/material":
                lang = cues.language(self.headers.get("X-Lang"))
                return self.send_data(200, self.server.studio.prep.upload(self.rfile, size))
            if not 0 < size <= 900000:
                raise ValueError("请求大小不正确")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("请求应是 JSON 对象")
            lang = cues.language(data.get("lang"))
            result = self.server.studio.api(self.path[5:], data)
            if isinstance(result, tuple):
                raw, tone, actual = result
                return self.send_data(200, raw, "audio/wav", {"X-Tone": tone, "X-Actual": actual})
            return self.send_data(200, result)
        except (ConnectionResetError, BrokenPipeError):
            return
        except ValueError as exc:
            return self.send_data(400, {"error": i18n.error(str(exc)[:180], lang)})
        except (KeyError, TypeError, AttributeError, OverflowError):
            return self.send_data(400, {"error": i18n.error("请检查输入格式", lang)})
        except Exception:
            return self.send_data(500, {"error": i18n.error("本机服务暂时不可用，请检查连接和语音包", lang)})


def server(studio, port):
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.token = secrets.token_hex(24)
    http.studio = studio
    return http


def main():
    if os.name == "nt" and getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW("AI Realtime Game Coach · AI娘")
        for stream in (sys.stdout, sys.stderr):
            if stream:
                stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bridge", action="store_true", help="Connect to local Coach v3 on 9884")
    p.add_argument("--assets", type=Path, default=Path.cwd(), help="Root containing voices and emo_clips")
    p.add_argument("--feed", type=Path, help="Your own JSON snapshot, refreshed at least every 10 s")
    p.add_argument("--lol-url", default=lol.DEFAULT_URL, help="Loopback address of the Live Client Data API")
    p.add_argument("--model", help="Name of an installed local Ollama model")
    p.add_argument("--prep-python", type=Path, help="Reuse this Python with PyTorch for the material tool")
    p.add_argument("--port", type=int, default=9897)
    p.add_argument("--no-browser", action="store_true")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--install-voice", action="store_true")
    group.add_argument("--start-voice", action="store_true")
    group.add_argument("--simulate", type=int, metavar="PORT", nargs="?", const=2998,
                       help="Serve a scripted match in the shape of Riot's Live Client Data API")
    args = p.parse_args()
    if args.install_voice or args.start_voice:
        from studio.setup_voice import manage
        return manage(args.assets, args.install_voice)
    if args.simulate:
        with sim.serve(args.simulate) as fake:
            print(f"Simulated match on http://127.0.0.1:{args.simulate}{lol.PATH}\nCtrl+C to stop", flush=True)
            try:
                fake.serve_forever()
            except KeyboardInterrupt:
                return
    try:
        studio = Studio(args.assets, args.bridge, args.feed, args.model, args.lol_url, args.prep_python)
    except ValueError as exc:
        raise SystemExit(str(exc))
    try:
        http = server(studio, args.port)
    except OSError:
        raise SystemExit(f"Cannot bind 127.0.0.1:{args.port}. Check the running studio or use --port.")
    with http:
        url = "http://127.0.0.1:" + str(http.server_port) + "/"
        print(f"AI娘 · AI Realtime Game Coach {__version__}    {url}\n关闭此窗口即停止 / Ctrl+C to stop", flush=True)
        if not args.no_browser:
            threading.Timer(.3, webbrowser.open, args=(url,)).start()
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


def launch():
    # Explicit legacy switches still start the workbench or the requested setup utility.
    args = sys.argv[1:]
    if "--studio" in args and "--hex" in args:
        raise SystemExit("Choose --hex or --studio, not both.")
    if "--hex" in args or (not args and os.name == "nt"):
        import importlib.util
        if "--hex" in args:
            sys.argv.remove("--hex")
        code = HOME / "hex"
        sys.path.insert(0, str(code))
        spec = importlib.util.spec_from_file_location("hexcoach", code / "lol_coach_pro_v3.py")
        program = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(program)
        except ModuleNotFoundError as exc:
            if getattr(sys, "frozen", False):
                raise SystemExit(f"Missing module {exc.name}. Please check your release download.") from None
            raise SystemExit(f"Missing module {exc.name}. Run python -m pip install -r requirements-hex.txt "
                             "or use python run.py --studio") from None
        return program.main()
    if "--studio" in args:
        sys.argv.remove("--studio")
    return main()


if __name__ == "__main__":
    launch()
