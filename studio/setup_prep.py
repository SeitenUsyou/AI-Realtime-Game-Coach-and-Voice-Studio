"""Opt-in runtime of the material tool: a private Python, PyTorch and two published models. Nothing is bundled."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request
from zipfile import ZipFile

from . import setup_voice

TORCH, AV, NUMPY = "2.14.1", "19.1.0", "2.5.5"
# Pinned by revision and SHA-256, so the mirror can only deliver the same bytes. Each file keeps its author's license.
HOSTS = ("https://huggingface.co/", "https://hf-mirror.com/")
MODELS = {
    "vocals.ckpt": dict(
        url="KimberleyJSN/melbandroformer/resolve/ac9b0614ab3cd7f77219e18ba494dfd93956c348/MelBandRoformer.ckpt",
        size=913106900, digest="87201f4d31afb5bc79993230fc49446918425574db48c01c405e44f365c7559e"),
    "dry.ckpt": dict(
        url="anvuew/dereverb_mel_band_roformer/resolve/cef05ad2b5b3145ea5c149d3ad5d1f8439b34d06/"
            "dereverb_mel_band_roformer_mono_anvuew_sdr_20.4029.ckpt",
        size=913097978, digest="f099ee717eb57fb0ad5eb0e7c9ad6787c36168140b61ce2b158b90c2c4ecee79"),
}


class Stopped(Exception):
    pass


def folder(root):
    return Path(root).resolve() / "runtime" / "prep"


def ready(root):
    """The Python to use and its extra import folder, or None while something is missing."""
    base = folder(root)
    try:
        found = json.loads((base / "ready.json").read_text("utf8"))
        whole = all((base / "models" / name).stat().st_size == spec["size"] for name, spec in MODELS.items())
        return found if whole and Path(found["python"]).is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def download(spec, path, tell=lambda done, total: None):
    """Resume a partial file, check size and hash, fall back to the mirror."""
    part = path.with_suffix(".part")
    problem = None
    for host in HOSTS:
        try:
            have = part.stat().st_size if part.exists() else 0
            if have < spec["size"]:
                request = urllib.request.Request(host + spec["url"], headers={"Range": f"bytes={have}-"} if have else {})
                with urllib.request.urlopen(request, timeout=60) as response, part.open("ab" if response.status == 206 else "wb") as out:
                    have = out.tell()
                    while block := response.read(1 << 20):
                        out.write(block)
                        have += len(block)
                        tell(have, spec["size"])
            digest = sha256()
            with part.open("rb") as file:
                while block := file.read(1 << 22):
                    digest.update(block)
            if digest.hexdigest() == spec["digest"]:
                part.replace(path)
                return
            part.unlink()
            problem = ValueError("下载文件校验失败，已停止。请确认网络后重试。")
        except (OSError, ValueError) as exc:
            problem = exc
    raise problem


def graphics():
    """Which PyTorch build fits this computer: cu126, cu130 or cpu."""
    try:
        smi = Path(os.environ["SystemRoot"]) / "System32/nvidia-smi.exe" if os.name == "nt" else "nvidia-smi"
        out = subprocess.run([str(smi), "--query-gpu=compute_cap,driver_version", "--format=csv,noheader"], capture_output=True,
                             text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        chip, driver = (float(part.strip().split(".")[0] + "." + (part.strip().split(".") + ["0"])[1]) for part in out.stdout.splitlines()[0].split(","))
    except (OSError, KeyError, IndexError, ValueError, subprocess.SubprocessError):
        return "cpu"
    if chip >= 7.5 and driver >= 580:
        return "cu130"
    return "cu126" if 5 <= chip < 12 and driver >= 560 else "cpu"


def shared(root):
    """IndexTTS already brought PyTorch along. Reuse it instead of downloading it twice."""
    python = Path(root).resolve() / "runtime" / ("index-tts-" + setup_voice.COMMIT) / ".venv/Scripts/python.exe"
    return python if python.is_file() else None


def install(root, tell=lambda **row: None, python=None, stopped=lambda: False):
    """tell(step=…, done=…, total=…) reports progress. python: an existing environment with PyTorch."""
    base = folder(root)
    models = base / "models"
    models.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", UV_CACHE_DIR=str(base / "cache"), UV_PYTHON_INSTALL_DIR=str(base / "python"),
               UV_PYTHON_BIN_DIR=str(base / "bin"), UV_LINK_MODE="copy", UV_NO_PROGRESS="1")
    for key in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH", "UV_PROJECT_ENVIRONMENT"):
        env.pop(key, None)

    def run(*args):
        job = subprocess.Popen([str(a) for a in args], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf8",
                               errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        lines = []
        while True:
            try:
                lines.append(job.communicate(timeout=1)[0] or "")
                break
            except subprocess.TimeoutExpired:
                if stopped():
                    job.kill()
                    job.communicate()
                    raise Stopped()
        if job.returncode:
            raise RuntimeError(lines[-1].strip()[-600:])

    def check(done, total, step):
        if stopped():
            raise Stopped()
        tell(step=step, done=done, total=total)

    tell(step="tools", done=0, total=0)
    if os.name == "nt":
        wheel, uv = base / "uv.whl", base / "uv.exe"
        setup_voice.fetch(setup_voice.UV, wheel)
        with ZipFile(wheel) as archive:
            name = next(n for n in archive.namelist() if n.endswith("/uv.exe"))
            with archive.open(name) as src, uv.open("wb") as out:
                shutil.copyfileobj(src, out)
    else:
        uv = shutil.which("uv") or "uv"
    tell(step="runtime", done=0, total=0)
    known, site = python or shared(root), None
    if known:
        site = base / "site"
        run(uv, "pip", "install", "--python", known, "--target", site, "--no-deps", "av>=13,<20")
    else:
        known = base / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        build = graphics()
        if not known.is_file():
            run(uv, "venv", "--managed-python", "--python", "3.12", base / "env")
        run(uv, "pip", "install", "--python", known, "--torch-backend", build, "torch==" + TORCH, "av==" + AV, "numpy==" + NUMPY)
    tell(step="check", done=0, total=0)
    env.update({"PYTHONPATH": str(site)} if site else {})
    run(known, "-c", "import torch, av, numpy")
    for name, spec in MODELS.items():
        path = models / name
        if not (path.exists() and path.stat().st_size == spec["size"]):
            download(spec, path, lambda done, total: check(done, total, name.partition(".")[0]))
    (base / "ready.json").write_text(json.dumps(dict(python=str(known), site=str(site) if site else None)), "utf8")
    shutil.rmtree(base / "cache", ignore_errors=True)
