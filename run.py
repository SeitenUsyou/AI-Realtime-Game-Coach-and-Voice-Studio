"""AI娘 · AI 游戏内实时教练和角色配音工作台. Python 3.10+, standard library."""
import argparse
import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import sys
import threading
import webbrowser

from studio import guide, links, live, review, voice, __version__

HOME = Path(__file__).resolve().parent
WEB = HOME / "web"
STATIC = frozenset({"index.html", "coach.jpg", "app.js", "app.css", "mark.svg"})
DEMO = [
    (79, 2, 2, False, True), (72, 2, 3, True, False), (54, 1, 3, True, False),
    (23, 2, 3, True, False), (0, 1, 1, False, False), (100, 1, 0, False, False)
]


class Studio:
    def __init__(self, assets, bridge=False, feed=None, model=None):
        self.assets, self.bridge, self.feed, self.model = assets, bridge, feed, model
        self.coach = live.Feed()

    def api(self, name, data):
        if name == "status":
            return dict(version=__version__, keys=live.DEFAULT_KEYS, winVoices=voice.windows_voices(),
                        voices=list(voice.voices(self.assets)),
                        bridge=self.bridge, connected=self.bridge and links.online(9884),
                        engine=links.online(9886) if voice.voices(self.assets) else False,
                        feed=bool(self.feed), model=self.model, windows=os.name == "nt")
        keys = live.keymap(data.get("keys"))
        if name == "live":
            mode = data.get("mode")
            if mode == "bridge" and self.bridge:
                return live.bridge_view(keys)
            if mode == "feed" and self.feed:
                frame, label = live.from_file(self.feed), "本机数据"
            elif mode == "demo":
                step = review.number(data.get("step", 0), "演示进度", 99999)
                hp, allies, enemies, combat, unspent = DEMO[step // 8 % len(DEMO)]
                frame = live.event(dict(clock=f"{8+(step//60)%60:02}:{step%60:02}", hp=hp,
                                        allies=allies, enemies=enemies, combat=combat,
                                        level=9+step//24%8, unspent=unspent))
                label = "模拟对局"
            else:
                raise ValueError("该来源未启用")
            ai = None
            if data.get("ai"):
                if not self.model:
                    raise ValueError("请通过 --model 启用 Ollama 模型")
                ai = live.local_ai(frame, self.model)
                if mode == "feed" and not live.still_current(frame, live.from_file(self.feed)):
                    raise ValueError("局面已经变化，本次 AI 回复已丢弃")
            return self.coach.update(frame, keys, label if not ai else "Ollama", ai)
        if name == "sample":
            return json.loads((HOME/"examples"/"match.json").read_text("utf8"))
        if name == "import":
            return review.import_summary(data.get("raw"))
        if name == "review":
            match = review.facts(data.get("match"))
            if data.get("ai") and self.model:
                result = links.ollama(match, self.model)
            elif data.get("ai"):
                raise ValueError("需要配置本地模型")
            else:
                result = review.local_review(match)
            for field in ("good", "fix", "drill", "voice"):
                result[field] = live.remap(result[field], live.DEFAULT_KEYS, keys)
            return result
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
        self.end_headers()
        self.wfile.write(raw)

    def allowed(self):
        host = self.headers.get("Host", "")
        return (host in ("127.0.0.1:" + str(self.server.server_port), "localhost:" + str(self.server.server_port))
                and self.headers.get("Origin", "http://"+host) == "http://"+host
                and self.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin"))

    def do_GET(self):
        if not self.allowed():
            return self.send_data(403, {})
        name = "index.html" if self.path == "/" else self.path[1:]
        if name == "guide.html":
            return self.send_data(200, guide.render().encode(), "text/html; charset=utf-8")
        if name == "guide.css":
            return self.send_data(200, (WEB / name).read_bytes(), "text/css")
        if name in guide.IMAGES:
            return self.send_data(200, (HOME / "docs" / name).read_bytes(), "image/jpeg")
        if name not in STATIC:
            return self.send_data(404, {})
        raw = (WEB / name).read_bytes()
        if name == "index.html":
            raw = raw.replace(b"SESSION_TOKEN", self.server.token.encode())
        mime = {"app.js": "text/javascript", "app.css": "text/css", "mark.svg": "image/svg+xml"}.get(name) or mimetypes.guess_type(name)[0]
        self.send_data(200, raw, mime or "application/octet-stream")

    def do_POST(self):
        if (not self.allowed() or not self.path.startswith("/api/") or
                self.headers.get("X-Studio") != self.server.token or self.headers.get_content_type() != "application/json"):
            return self.send_data(403, {"error": "请从本机打开工作台，重启后请刷新页面"})
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 900000:
                raise ValueError("请求大小不正确")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("请求应是 JSON 对象")
            result = self.server.studio.api(self.path[5:], data)
            if isinstance(result, tuple):
                raw, tone, actual = result
                return self.send_data(200, raw, "audio/wav", {"X-Tone": tone, "X-Actual": actual})
            return self.send_data(200, result)
        except (ConnectionResetError, BrokenPipeError):
            return
        except ValueError as exc:
            return self.send_data(400, {"error": str(exc)[:180]})
        except (KeyError, TypeError, AttributeError, OverflowError):
            return self.send_data(400, {"error": "请检查输入格式"})
        except Exception:
            return self.send_data(500, {"error": "本机服务暂时不可用，请检查连接和语音包"})


def server(studio, port):
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.token = secrets.token_hex(24)
    http.studio = studio
    return http


def main():
    if os.name == "nt" and getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW("AI娘 · AI 游戏内实时教练和角色配音工作台")
        for stream in (sys.stdout, sys.stderr):
            if stream:
                stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bridge", action="store_true", help="Connect to local Coach v3 on 9884")
    p.add_argument("--assets", type=Path, default=Path.cwd(), help="Root containing voices and emo_clips")
    p.add_argument("--feed", type=Path, help="Live JSON snapshot, refreshed at least every 10 s")
    p.add_argument("--model", help="Name of an installed local Ollama model")
    p.add_argument("--port", type=int, default=9897)
    p.add_argument("--no-browser", action="store_true")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--install-voice", action="store_true")
    group.add_argument("--start-voice", action="store_true")
    args = p.parse_args()
    if args.install_voice or args.start_voice:
        from studio.setup_voice import manage
        return manage(args.assets, args.install_voice)
    studio = Studio(args.assets, args.bridge, args.feed, args.model)
    try:
        http = server(studio, args.port)
    except OSError:
        raise SystemExit(f"Cannot bind 127.0.0.1:{args.port}. Check the running studio or use --port.")
    with http:
        url = "http://127.0.0.1:" + str(http.server_port) + "/"
        print(f"AI娘 · AI 游戏内实时教练和角色配音工作台 {__version__}    {url}\nCtrl+C to stop", flush=True)
        if not args.no_browser:
            threading.Timer(.3, webbrowser.open, args=(url,)).start()
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
