"""Start the packaged program and play a whole simulated match through it."""
from contextlib import contextmanager
import json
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
def running(program, *options):
    """Start the program and hand over its page. It is closed again at the end."""
    command = [str(program)] if program.suffix == ".exe" else [sys.executable, "-B", str(program)]
    app = subprocess.Popen([*command, "--no-browser", "--port", str(PORT), *options])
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
        yield re.search(r'name="session" content="(\w+)"', page)[1]
    finally:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(app.pid)], capture_output=True)
        app.kill()


def main():
    with running(Path(sys.argv[1]) if len(sys.argv) > 1 else EXE) as token:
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
