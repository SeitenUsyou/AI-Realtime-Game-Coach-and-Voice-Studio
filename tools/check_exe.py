"""Start the packaged program and play a whole simulated match through it."""
from contextlib import contextmanager
import json
import os
import tempfile
import urllib.error
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import urllib.request

EXE = Path("dist/AI-Game-Coach.exe")
VERSION = Path(__file__).resolve().parents[1].joinpath("VERSION").read_text().strip()
with socket.socket() as probe:  # a free port, so that a workbench which is already open cannot answer for this one
    probe.bind(("127.0.0.1", 0))
    PORT = probe.getsockname()[1]
HOME = f"http://127.0.0.1:{PORT}/"


def ask(name, token, /, **body):
    request = urllib.request.Request(HOME + "api/" + name, json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "X-Studio": token})
    return json.loads(urllib.request.urlopen(request, timeout=15).read())


@contextmanager
def running(program, *options, hex_mode=False):
    """Start the program and hand over its page. It is closed again at the end."""
    command = [str(program)] if program.suffix == ".exe" else [sys.executable, "-B", str(program)]
    mode = ["--hex", "--quiet"] if hex_mode else ["--studio", "--no-browser", "--lol-url", "http://127.0.0.1:1"]
    scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    child_env = {k: v for k, v in os.environ.items() if not k.upper().endswith(("_TOKEN", "_KEY", "_SECRET"))}
    child_env.update(LOCALAPPDATA=scratch.name, APPDATA=scratch.name, HOME=scratch.name,
                     USERPROFILE=scratch.name, NO_PROXY="localhost,127.0.0.1")
    app = subprocess.Popen([*command, *mode, "--port", str(PORT), *options], env=child_env)
    try:
        for _ in range(60):
            time.sleep(.5)
            if app.poll() is not None:
                raise SystemExit("The packaged program closed by itself")
            try:
                page = urllib.request.urlopen(HOME, timeout=2).read().decode()
                break
            except OSError:
                continue
        else:
            raise SystemExit("The packaged server did not start")
        if hex_mode:
            yield page
            return
        yield re.search(r'name="session" content="(\w+)"', page)[1]
    finally:
        if sys.platform == "win32" and app.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(app.pid)], capture_output=True)
        if app.poll() is None:
            app.kill()
        app.wait(10)
        scratch.cleanup()


def main():
    program = Path(sys.argv[1]) if len(sys.argv) > 1 else EXE
    with running(program, hex_mode=True) as page:
        assert "等待接回" in page and "__HEX_SESSION__" not in page

        def get(route):
            return json.loads(urllib.request.urlopen(HOME + "api/" + route, timeout=10).read())

        assert get("health")["ok"]
        state = get("state")
        assert (state["edition"], state["coach_revision"], state["coach_patch"]) == ("Hex", 12, 2)
        defaults = state["cfg"]
        assert not defaults["bridge_enabled"] and not defaults["save_shots"] and not defaults["auto_enabled"]
        assert defaults["send_images"] == "game" and not defaults["auto_no_images"]
        assert len(get("champs")) >= 170
        assert get("guide/Ahri")
        try:
            urllib.request.urlopen(urllib.request.Request(HOME + "api/settings", data=b"{}"), timeout=4)
        except urllib.error.HTTPError as exc:
            assert exc.code == 403, exc.code
        else:
            raise AssertionError("missing session header was not rejected")
        print("OK Hex", state["coach_revision"], "offline mode, no game or login")
    with running(program) as token:
        for name in ("app.js", "words.js", "output.js", "tick.js", "prep.js", "app.css", "mark.svg", "guide.html", "guide.en.html", "live.jpg", "live.en.jpg"):
            assert len(urllib.request.urlopen(HOME + name, timeout=5).read()) > 100, name
        status = ask("status", token)
        assert status["version"] == VERSION, status["version"]
        end = ask("live", token, mode="demo", step=119, lang="en")
        assert end["ended"]["kda"] == "8/4/15", end
        assert ask("live", token, mode="lol", lang="en")["phase"] == "waiting"
        assert ask("review", token, match=end["ended"], lang="en")["habit"] == "regroup"
        print("OK", status["version"], len(status["winVoices"]), "Windows voices")


if __name__ == "__main__":
    main()
