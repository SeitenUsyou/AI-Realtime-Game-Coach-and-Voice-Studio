"""Build both Windows entry points with one allow-listed set of inputs."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from build_dictation import build as build_dictation

DATA = (("studio/index_server.py", "studio"), ("studio/prep_worker.py", "studio"),
        ("studio/prep_net.py", "studio"), ("studio/riotgames.pem", "studio"),
        ("web", "web"), ("docs", "docs"), ("examples/match.json", "examples"))

# Never bundle the working directory. No machine-specific settings, speech assets or model weights.
MODULES = {
    "coach_v3": """base brain capture card_reader claude_cli coach_accounts coach_keys coach_memory
                   codex_proxy conversation_link deep deep_read gpt_cli hotkeys item_upgrades
                   lesson_repair lobby_chat local_personas logbook match_chat match_events match_focus
                   match_session minimax_billing public_stories refdata role_cards usage_book voice_grants watch""",
    "voice_v2": """blips cloud_clips cloud_speech coach_audio coach_subtitles local_server lounge_audio
                   minimax_workshop moods output_device session_player speech_route speech_text
                   voice_client voice_input""",
}
HIDDEN = """fastapi uvicorn pydantic requests urllib3 PIL.Image PIL.ImageGrab PIL.ImageOps
            PIL.ImageStat PIL.ImageDraw PIL.ImageFont numpy soundfile starlette.concurrency sqlite3 hmac
            wave winsound xml.etree.ElementTree ctypes.wintypes statistics difflib asyncio
            multiprocessing concurrent.futures urllib.parse email.utils platform queue
            html weakref secrets uuid threading webbrowser""".split()


def stage(folder):
    files = [Path("lol_coach_pro_v3.py")]
    for name, names in MODULES.items():
        files.extend(Path(name, module + ".py") for module in names.split())
    files.extend(Path("coach_v3", name) for name in ("ui.html", "game_data.json", "guides.json", "watch.json"))
    cards = "R01-claude R02-gpt R03-grok R04-gemini R05-deepseek R06-qwen R07-kimi".split()
    files.extend(Path("coach_v3/role_cards", key + ".md") for key in cards)
    for path in files:
        source = Path("hex", path)
        if source.is_symlink() or not source.resolve(strict=True).is_relative_to(Path("hex").resolve()):
            raise ValueError(f"Unexpected release path {path}")
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, folder / path)
    build_dictation(folder / "voice_v2")


def main():
    if os.environ.get("GITHUB_ACTIONS") == "true":
        subprocess.run([sys.executable, "-m", "pip", "install", "--only-binary=:all:",
                        "-r", "requirements-hex.txt"], check=True)
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "tools/check_hex.py"], check=True)
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
               "--clean", "--name", "AI-Game-Coach", "--collect-data", "certifi"]
    for module in HIDDEN:
        command += ["--hidden-import", module]
    with tempfile.TemporaryDirectory(prefix="hex-build-") as tmp:
        folder = Path(tmp, "hex")
        stage(folder)
        for source, dest in (*DATA, (folder, "hex")):
            command += ["--add-data", f"{source};{dest}"]
        subprocess.run([*command, "run.py"], check=True)


if __name__ == "__main__":
    main()
