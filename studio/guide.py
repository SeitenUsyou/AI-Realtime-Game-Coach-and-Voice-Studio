"""Build the offline walkthrough from the same guide shown on GitHub."""
import base64
from html import escape
from pathlib import Path
import re

HOME = Path(__file__).resolve().parents[1]
IMAGES = ("live.jpg", "voice.jpg", "review.jpg", "prep.jpg", "live.en.jpg", "voice.en.jpg", "review.en.jpg", "prep.en.jpg")


GUIDES = {"zh": "docs/start.md", "en": "docs/start.en.md"}


def text(lang="zh"):
    return (HOME / GUIDES[lang]).read_text(encoding="utf-8")


def plain():
    lines = [s.lstrip("# ").replace("**", "") for s in text().splitlines() if not s.startswith("![")]
    return re.sub(r"\[([^]]+)\]\((https://[^)]+)\)", r"\1　\2", "\n".join(lines))


def render(offline=False, lang="zh"):
    style = '<link rel="stylesheet" href="/guide.css">'
    if offline:
        style = "<style>" + (HOME / "web/guide.css").read_text("utf8") + "</style>"
    parts, nav = [], []
    back, name = ("Contents", "Beginner guide") if lang == "en" else ("返回目录", "新手图文教程")
    for raw in text(lang).splitlines():
        if not raw.strip():
            continue
        line = escape(raw)
        line = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", line)
        image = re.fullmatch(r"!\[([^]]+)\]\(([^)]+)\)", line)
        if image:
            alt, file = image.groups()
            if file not in IMAGES:
                raise ValueError("Unexpected screenshot")
            src = "/" + file
            if offline:
                src = "data:image/jpeg;base64," + base64.b64encode((HOME / "docs" / file).read_bytes()).decode()
            parts.append(f'<figure><img src="{src}" alt="{alt}"><figcaption>{alt}</figcaption></figure>')
            continue
        line = re.sub(r"\[([^]]+)\]\((https?://[^)]+)\)", r'<a href="\2" target="_blank" rel="noreferrer">\1 ↗</a>', line)
        if line.startswith("# "):
            parts.append(f"<h1>{line[2:]}</h1>")
        elif line.startswith("## "):
            key = "s" + str(len(nav))
            nav.append(f'<a href="#{key}">{line[3:]}</a>')
            parts.append(f'<h2 id="{key}">{line[3:]} <a href="#top">↑ {back}</a></h2>')
        elif line.startswith("### "):
            parts.append(f"<h3>{line[4:]}</h3>")
        else:
            kind = "step" if re.match(r"^\d+\. ", line) else "note" if line.startswith("**") else ""
            parts.append(f'<p class="{kind}">{line}</p>')
    parts.insert(2, '<nav>' + "".join(nav) + '</nav>')
    return (f'<!doctype html><html lang="{"en" if lang == "en" else "zh-CN"}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>AI娘 · AI Realtime Game Coach · {name}</title>' + style +
            f'</head><body><main id="top"><small>AI娘 · AI Realtime Game Coach　/　{name}</small>'
            + "".join(parts) + '</main></body></html>')
