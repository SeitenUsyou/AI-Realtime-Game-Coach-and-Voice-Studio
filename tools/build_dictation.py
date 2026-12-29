"""Compile the offline helper from reviewed source. No recording or download."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "hex/voice_v2/CoachDictation.cs"


def build(destination):
    fx = Path(os.environ["SystemRoot"]) / "Microsoft.NET"
    csc = next((fx / bit / "v4.0.30319/csc.exe" for bit in ("Framework64", "Framework")
                if (fx / bit / "v4.0.30319/csc.exe").is_file()), None)
    speech = next((fx / "assembly/GAC_MSIL/System.Speech").glob("v4.*/System.Speech.dll"), None)
    if not csc or not speech:
        raise SystemExit("Install Windows .NET Framework 4.x with System.Speech to build dictation.")
    destination.mkdir(parents=True, exist_ok=True)
    exe = destination / "CoachDictation.exe"
    subprocess.run([str(csc), "/nologo", "/optimize+", "/codepage:65001", "/target:exe",
                    f"/reference:{speech}", f"/out:{exe}", str(SOURCE)], check=True)
    exe.with_suffix(".sha256").write_text(sha256(exe.read_bytes()).hexdigest() + "\n", "ascii")


if __name__ == "__main__":
    build(SOURCE.parent)
