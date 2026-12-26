"""Release notes = the newest changelog section plus download help."""
from pathlib import Path
import re
import sys

tag, repo, commit = sys.argv[1:4]
log = (Path(__file__).resolve().parents[1] / "CHANGELOG.md").read_text("utf8")
section = re.search(rf"^## {re.escape(tag.lstrip('v'))}\b[^\n]*\n(.*?)(?=^## |\Z)", log, re.S | re.M)
if not section:
    raise SystemExit("Add a changelog section for " + tag)
base = f"https://github.com/{repo}/blob/{commit}"
sys.stdout.reconfigure(encoding="utf-8")
print(section[1].strip())
print(f"""
---
**Windows x64**: download `AI-Game-Coach-Windows.zip`, extract everything, open 00 for the guide or 01 to start. [Guide]({base}/docs/start.en.md) · [Full manual]({base}/docs/manual.en.md)

**Windows 用户**：下载 `AI-Game-Coach-Windows.zip`，全部解压，双击 00 看教程，双击 01 打开。[图文教程]({base}/docs/start.md) · [完整说明书]({base}/docs/manual.md)

The program is not code-signed. Compare the download with `SHA256SUMS.txt`. / 程序未签名，可用 `SHA256SUMS.txt` 核对。""")
