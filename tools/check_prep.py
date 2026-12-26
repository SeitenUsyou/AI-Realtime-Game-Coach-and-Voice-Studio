"""Install the optional material tool through the running program and clean the sample of the web demo.

Downloads about 2 GB, or more with an NVIDIA card. By default everything happens in a temporary folder.

python tools/check_prep.py
python tools/check_prep.py --program dist/AI-Game-Coach.exe
python tools/check_prep.py --assets FOLDER --prep-python PYTHON_WITH_PYTORCH --file recording.mp4
"""
import argparse
from array import array
import io
import json
import math
from pathlib import Path
import shutil
import tempfile
import time
import urllib.request
import wave

from check_exe import HOME, ask, running

ROOT = Path(__file__).resolve().parents[1]


def follow(token, what):
    last = place = None
    while True:
        state = ask("prep-state", token, lang="en")
        if state["phase"] not in ("installing", "working"):
            break
        place = state.get("gpu", place)
        if state["step"] != last:
            last = state["step"]
            print(f"{what}: {last}", flush=True)
        time.sleep(.3)
    if state.get("error"):
        raise SystemExit(f"{what} failed: {state['error']}")
    return state, "graphics card" if place else "processor"


def send(name, token, data, kind):
    request = urllib.request.Request(HOME + "api/" + name, data, {"Content-Type": kind, "X-Studio": token})
    return urllib.request.urlopen(request, timeout=60).read()


def quiet(raw):
    """dB between the loudest and the quietest half second."""
    with wave.open(io.BytesIO(raw)) as file:
        sound, rate = array("h", file.readframes(file.getnframes())), file.getframerate()
    step = rate // 2
    levels = [math.sqrt(sum(x * x for x in sound[n:n + step]) / step) + 1 for n in range(0, len(sound) - step, step)]
    return 20 * math.log10(max(levels) / min(levels))


def check(args, folder):
    options = ["--assets", str(folder)] + (["--prep-python", str(args.prep_python)] if args.prep_python else [])
    with running(args.program, *options) as token:
        if not ask("prep-state", token)["installed"]:
            began = time.time()
            ask("prep-install", token)
            follow(token, "install")
            print(f"installed in {time.time() - began:.0f} s")
        send("material", token, args.file.read_bytes(), "application/octet-stream")
        began = time.time()
        ask("prep-start", token)
        done, place = follow(token, "clean")
        span = quiet(send("prep-voice", token, b"{}", "application/json"))
        print(f"{done['seconds']} s of sound took {time.time() - began:.0f} s on the {place}, {len(done['clips'])} clip(s), pauses {span:.0f} dB below the voice")
        if not done["clips"] or span < 35:
            raise SystemExit("The voice was not cleaned")
        kept = ask("prep-save", token, id=1, name="prep-check", slot="A")
        if "prep-check/A" not in json.dumps(ask("status", token)["voices"]):
            raise SystemExit("The clip did not become a voice")
        (folder / kept["file"]).unlink()
        (folder / "voices" / "prep-check").rmdir()
        ask("prep-clear", token)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--program", type=Path, default=ROOT / "run.py")
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--prep-python", type=Path)
    parser.add_argument("--file", type=Path, default=ROOT / "demo" / "voice" / "material-zh-before.mp3")
    args = parser.parse_args()
    folder = (args.assets or Path(tempfile.mkdtemp())).resolve()
    try:
        check(args, folder)
    finally:
        if not args.assets:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
