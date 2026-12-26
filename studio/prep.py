"""Turn the user's own audio or video into a character voice: remove music and echo, cut reference clips.

The heavy work runs in a separate process (prep_worker.py) with its own optional runtime (setup_prep.py).
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading

from . import cues, i18n, moods, setup_prep

LIMIT = 4 << 30
MINUTES = 30
SLOTS = ("A", "B", "C")
PROBLEMS = {
    "unreadable": "读不了这个文件。请换成常见的音频或视频格式，例如 MP3、WAV、MP4、MKV",
    "no_audio": "这个视频里没有声音",
    "range": "开始时间超过了素材长度",
    "silent": "素材太短，或者几乎没有声音",
    "no_voice": "没有找到 3 秒以上的连续人声。请换一段说话更多的素材",
    "memory": "内存不够。请关掉游戏和其他大程序，或者选短一点的一段再试",
}
CRASH = "处理程序意外停止。请重试，仍然不行就重新安装素材工具"


def seconds(raw):
    """'1:05', '65' or '' to seconds."""
    raw = str(raw if raw is not None else "").strip().replace("：", ":")
    if not raw:
        return 0
    if not re.fullmatch(r"(\d{1,2}:)?\d{1,3}:[0-5]\d|\d{1,5}(\.\d)?", raw):
        raise ValueError("时间请写成 分:秒，例如 1:05")
    total = 0.0
    for part in raw.split(":"):
        total = total * 60 + float(part)
    return total


class Prep:
    def __init__(self, assets, python=None):
        self.assets, self.python = Path(assets).resolve(), python
        self.folder = self.assets / "runtime" / "material"
        self.lock = threading.Lock()
        self.job, self.halt = None, False
        self.worker = Path(__file__).with_name("prep_worker.py")
        self.state = dict(phase="idle")

    # ---- what the page can ask for
    def api(self, name, data):
        if name == "state":
            now = dict(self.state, installed=bool(setup_prep.ready(self.assets)))
            if "error" in now:
                now["error"] = i18n.error(now["error"], cues.language(data.get("lang")))
            return now
        if name == "stop":
            return self.stop()
        if name == "clip":
            return self.clip(data.get("id"), data.get("original") is True), "", ""
        if name == "voice":
            return self.file("voice.wav"), "", ""
        if name == "save":
            return self.save(data)
        if name == "install":
            return self.begin("installing", self.install)
        if name == "start":
            return self.start(data)
        if name == "clear":
            if self.busy():
                raise ValueError("素材正在处理，请先停止")
            self.wipe()
            self.state = dict(phase="idle")
            return self.state
        raise ValueError("未启用此操作")

    def busy(self):
        return self.state["phase"] in ("installing", "working")

    def wipe(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def begin(self, phase, work, *args):
        with self.lock:
            if self.busy():
                raise ValueError("素材正在处理，请先停止")
            self.halt = False
            self.state = dict(phase=phase, step="start", done=0, total=0)
        threading.Thread(target=self.guard, args=(work, *args), daemon=True).start()
        return self.state

    def guard(self, work, *args):
        try:
            work(*args)
        except setup_prep.Stopped:
            self.state = dict(phase="idle")
        except (ValueError, OSError, RuntimeError) as exc:
            print("素材工具 / Material tool:", exc, flush=True)
            text = str(exc) if isinstance(exc, ValueError) else "安装没有完成。请检查网络和磁盘空间，再点一次安装，已下载的部分会接着用" \
                if self.state["phase"] == "installing" else CRASH
            self.state = dict(phase="failed", error=text)

    def stop(self):
        self.halt = True
        job = self.job
        if job and job.poll() is None:
            job.kill()
        return dict(ok=True)

    # ---- installing
    def install(self):
        setup_prep.install(self.assets, lambda **row: self.state.update(row), self.python, lambda: self.halt)
        self.state = dict(phase="idle", fresh=True)

    # ---- one file at a time
    def upload(self, stream, size):
        """Copy the chosen file to the working folder. It is deleted again as soon as it has been read."""
        if not 0 < size <= LIMIT:
            raise ValueError("文件不能超过 4 GB。请先剪短，或者只导出声音")
        if self.busy():
            raise ValueError("素材正在处理，请先停止")
        if not setup_prep.ready(self.assets):
            raise ValueError("请先安装素材工具")
        self.wipe()
        self.folder.mkdir(parents=True)
        if shutil.disk_usage(self.folder).free < size + (1 << 30):
            raise ValueError("磁盘空间不够")
        self.state = dict(phase="idle")
        with (self.folder / "source").open("wb") as out:
            left = size
            while left:
                block = stream.read(min(left, 1 << 20))
                if not block:
                    self.wipe()
                    raise ValueError("文件没有传完，请重试")
                out.write(block)
                left -= len(block)
        return dict(ok=True)

    def start(self, data):
        begin, end = seconds(data.get("from")), seconds(data.get("to"))
        if end and end - begin < 3:
            raise ValueError("结束时间要比开始时间晚至少 3 秒")
        if not (self.folder / "source").is_file():
            raise ValueError("请先选择一个音频或视频文件")
        tool = setup_prep.ready(self.assets)
        if not tool:
            raise ValueError("请先安装素材工具")
        command = [tool["python"], "-B", "-u", str(self.worker), "--folder", str(self.folder),
                   "--models", str(setup_prep.folder(self.assets) / "models"), "--start", str(begin),
                   "--seconds", str(min(end - begin, MINUTES * 60) if end else MINUTES * 60)]
        command += ["--music"] * (data.get("music") is not False) + ["--echo"] * (data.get("echo") is not False)
        return self.begin("working", self.work, command, tool.get("site"))

    def work(self, command, site):
        env = {key: value for key, value in os.environ.items() if key not in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV")}
        env.update(PYTHONUTF8="1", **({"PYTHONPATH": site} if site else {}))
        if os.name == "nt" and getattr(sys, "frozen", False):
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        quiet = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        with (self.folder / "worker.log").open("w+", encoding="utf8", errors="replace") as log:
            job = self.job = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf8", creationflags=quiet)
            error = None
            with job.stdout:
                for line in job.stdout:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("error"):
                        error = PROBLEMS.get(row["error"], CRASH)
                    elif row.get("step") == "loaded":
                        (self.folder / "source").unlink(missing_ok=True)
                    elif row.get("step") == "done":
                        self.state.update(clips=row["clips"], seconds=row["seconds"], cropped=row["cropped"])
                    else:
                        self.state.update(row)
            job.wait()
            if self.halt:
                self.wipe_soon(log)
                raise setup_prep.Stopped()
            if job.returncode or "clips" not in self.state:
                log.seek(0)
                raise RuntimeError(log.read()[-600:]) if not error else ValueError(error)
        self.state = dict(phase="done", **{key: self.state[key] for key in ("clips", "seconds", "cropped")})

    def wipe_soon(self, log):
        log.close()  # Windows cannot delete an open file
        self.wipe()

    # ---- results
    def file(self, name):
        path = self.folder / name
        if self.state["phase"] != "done" or not path.is_file():
            raise ValueError("这段录音已经不在了，请重新处理素材")
        return path.read_bytes()

    def clip(self, number, original=False):
        if type(number) is not int or number not in [row["id"] for row in self.state.get("clips", ())]:
            raise ValueError("这段录音已经不在了，请重新处理素材")
        return self.file(f"clip-{number:02}{'-original' if original else ''}.wav")

    def save(self, data):
        """Copy a clip into voices/<name>/<A|B|C>.wav, or into emo_clips/<name>/<mood>.wav."""
        name, slot = str(data.get("name") or "").strip().lower(), data.get("slot")
        if not re.fullmatch("[a-z0-9_-]{1,32}", name) or re.fullmatch("con|prn|aux|nul|com[0-9]|lpt[0-9]", name):
            raise ValueError("角色名只能用小写英文字母、数字、- 和 _")
        raw = self.clip(data.get("id"))
        if slot in SLOTS:
            path = self.assets / "voices" / name / (slot + ".wav")
            if path.exists() and data.get("replace") is not True:
                return dict(exists=True)
        elif slot in moods.MOODS:
            folder = self.assets / "emo_clips" / name
            path = next(p for p in (folder / (slot + tail + ".wav") for tail in ("", *(f"_{n}" for n in range(2, 100)))) if not p.exists())
        else:
            raise ValueError("请选择参考音 A、B、C 或一种语气")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return dict(ok=True, voice=f"{name}/{slot}" if slot in SLOTS else None, file=f"{path.parent.parent.name}/{name}/{path.name}")
