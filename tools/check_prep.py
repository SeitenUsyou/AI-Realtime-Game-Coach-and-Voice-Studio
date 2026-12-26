"""Install the optional material tool and clean the sample of the web demo. Downloads about 2 GB, or more with an NVIDIA card.

python tools/check_prep.py [folder for the runtime] [a Python that already has PyTorch] [a file to clean instead of the sample]
"""
from array import array
import math
from pathlib import Path
import shutil
import sys
import tempfile
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio import prep, setup_prep  # noqa: E402

SAMPLE = ROOT / "demo" / "voice" / "material-zh-before.mp3"


def follow(tool, what):
    last = place = None
    while tool.busy():
        step = tool.state.get("step")
        place = tool.state.get("gpu", place)
        if step != last:
            print(f"{what}: {step}", flush=True)
            last = step
        time.sleep(.2)
    if tool.state.get("error"):
        raise SystemExit(f"{what} failed: {tool.state['error']}")
    return "graphics card" if place else "processor"


def quiet(path):
    """dB between the loudest and the quietest half second."""
    with wave.open(str(path)) as file:
        sound, rate = array("h", file.readframes(file.getnframes())), file.getframerate()
    step = rate // 2
    levels = [math.sqrt(sum(x * x for x in sound[n:n + step]) / step) + 1 for n in range(0, len(sound) - step, step)]
    return 20 * math.log10(max(levels) / min(levels))


def main(folder, python=None, sample=SAMPLE):
    tool = prep.Prep(folder, python)
    if not setup_prep.ready(folder):
        tool.api("install", {})
        follow(tool, "install")
    sample = Path(sample)
    with sample.open("rb") as file:
        tool.upload(file, sample.stat().st_size)
    began = time.time()
    tool.api("start", {})
    gpu = follow(tool, "clean")
    done = tool.api("state", {})
    span = quiet(tool.folder / "voice.wav")
    print(f"{done['seconds']} s of sound took {time.time() - began:.0f} s on the {gpu}, {len(done['clips'])} clip(s), pauses {span:.0f} dB below the voice")
    if not done["clips"] or span < 35:
        raise SystemExit("The voice was not cleaned")
    kept = tool.api("save", dict(id=1, name="prep-check", slot="A"))
    if not (Path(folder) / kept["file"]).is_file():
        raise SystemExit("The clip was not saved")
    shutil.rmtree(Path(folder) / "voices" / "prep-check")
    tool.api("clear", {})
    if not any((Path(folder) / "voices").iterdir()):
        (Path(folder) / "voices").rmdir()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main(Path(sys.argv[1]).resolve(), *sys.argv[2:])
    else:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
            main(Path(place).resolve())
