"""Build the standalone Windows program. Used by both workflows, so the bundled files cannot drift apart."""
import subprocess
import sys

DATA = (("studio/index_server.py", "studio"), ("studio/prep_worker.py", "studio"), ("studio/prep_net.py", "studio"), ("studio/riotgames.pem", "studio"), ("web", "web"), ("docs", "docs"),
        ("examples/match.json", "examples"))

if __name__ == "__main__":
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--name", "AI-Game-Coach"]
    for source, folder in DATA:
        command += ["--add-data", f"{source};{folder}"]
    raise SystemExit(subprocess.call([*command, "run.py"]))
