"""Build a portable starter kit from the tested executable in dist/."""
from hashlib import sha256
from studio import guide
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

DIST = Path("dist")
EXE = DIST / "AI-Game-Coach.exe"
ZIP = DIST / "AI-Game-Coach-Windows.zip"
BASE = "AI-Game-Coach/"
START = r"""@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
"""
AI = r"""where.exe ollama.exe >nul 2>&1
if errorlevel 1 (
  echo Install Ollama for Windows first, then reopen this launcher.
  echo https://ollama.com/download/windows
  pause
  exit /b 1
)
ollama.exe list >nul
if errorlevel 1 (
  echo Please open Ollama from the Start menu first.
  pause
  exit /b 1
)
ollama.exe show qwen2.5:3b >nul 2>&1
if errorlevel 1 (
  choice /c YN /m "Download qwen2.5:3b with Ollama now"
  if errorlevel 2 exit /b 0
  ollama.exe pull qwen2.5:3b || (pause & exit /b 1)
)
"""
TASKS = {"01-启动海斗.cmd": "--hex", "05-打开工作台.cmd": "--studio", "02-安装角色引擎.cmd": "--install-voice",
         "03-启动角色引擎.cmd": "--start-voice", "04-本地AI工作台.cmd": "--model qwen2.5:3b"}


def build():
    with ZipFile(ZIP, "w", compression=ZIP_DEFLATED) as archive:
        for path in (EXE, Path("LICENSE")):
            archive.write(path, BASE + path.name)
        for name, arg in TASKS.items():
            cmd = START + (AI if name.startswith("04") else "")
            cmd += '".\\AI-Game-Coach.exe" ' + arg + '\n' + ('pause\n' if name.startswith("02") else 'if errorlevel 1 pause\n')
            archive.writestr(BASE + name, cmd.replace("\n", "\r\n").encode("ascii"))
        for folder in ("voices/actor/", "emo_clips/actor/", "theme/"):
            archive.writestr(BASE + folder, "")
        archive.writestr(BASE + "00-第一次用请看这里.html", guide.render(offline=True).encode("utf8"))
        archive.writestr(BASE + "00-English-guide.html", guide.render(offline=True, lang="en").encode("utf8"))
        archive.writestr(BASE + "新手指南.txt", guide.plain().replace("\n", "\r\n").encode("utf-8-sig"))
    with ZipFile(ZIP) as archive:
        if archive.testzip() or archive.read(BASE + EXE.name) != EXE.read_bytes():
            raise ValueError("Archive verification failed")
    (DIST / "SHA256SUMS.txt").write_bytes("".join(
        f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (EXE, ZIP)).encode("ascii"))


if __name__ == "__main__":
    build()
