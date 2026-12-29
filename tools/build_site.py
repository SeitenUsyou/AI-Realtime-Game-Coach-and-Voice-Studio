"""Build site/: the interface with the simulated match, for GitHub Pages. No server, no data collection."""
import json
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run import Studio  # noqa: E402
from studio import cues, guide, live, sim, __version__  # noqa: E402

ABOUT = ('<meta name="description" content="Try a simulated League of Legends match with spoken cues, short alerts and a post-game review. Free and open source.">'
         '<meta property="og:title" content="AI Realtime Game Coach &amp; Voice Studio"><meta property="og:image" content="cover.png">'
         '<script defer src="static.js"></script>')


def record():
    out = dict(status=dict(web=True, version=__version__, keys=live.DEFAULT_KEYS, winVoices={}, voices=[], bridge=False, connected=False,
                           engine=False, feed=False, model=None, windows=False, banner=False, habits={}, coaches=["neko", "sweet", "calm"]),
               frames={}, starts={}, reviews={}, samples={}, books={})
    for lang in ("zh", "en"):
        app = Studio(ROOT)
        ask = lambda name, **body: app.api(name, dict(body, lang=lang))
        out["status"]["habits"][lang] = {key: cues.habit(key, lang) for key in cues.HABITS}
        out["frames"][lang] = [ask("live", mode="demo", step=step) for step in range(sim.LENGTH)]
        out["books"][lang] = out["frames"][lang][-1]["book"]["notes"]
        for frame in out["frames"][lang]:
            frame["rev"] = frame.pop("book")["rev"]
        out["starts"][lang] = {key: dict(zip(("line", "why"), cues.say("start_habit", lang, habit=cues.habit(key, lang)))) for key in cues.HABITS}
        out["samples"][lang] = ask("sample")
        out["reviews"][lang] = [ask("review", match=m) for m in (out["frames"][lang][-1]["ended"], out["samples"][lang])]
    return out


def spoken(demo):
    rows = [row["line"] for lang in demo["frames"].values() for row in lang]
    rows += [row["line"] for lang in demo["starts"].values() for row in lang.values()]
    rows += [row["voice"] for lang in demo["reviews"].values() for row in lang]
    words = (ROOT / "web" / "words.js").read_text("utf8")
    rows += [re.sub(r"^\[.+?\]\s*", "", text) for text in re.findall(r'scriptFirst:"(.+?)"', words)]
    return set(filter(None, rows))


def main():
    site = ROOT / "site"
    shutil.rmtree(site, ignore_errors=True)
    shutil.copytree(ROOT / "web", site)
    page = (site / "index.html").read_text("utf8").replace("SESSION_TOKEN", "static").replace("<!--STATIC-->", ABOUT)
    (site / "index.html").write_text(page, "utf8")
    demo = record()
    (site / "demo.json").write_text(json.dumps(demo, ensure_ascii=False, separators=(",", ":")), "utf8")
    for name, lang in (("guide.html", "zh"), ("guide.en.html", "en")):
        text = guide.render(lang=lang).replace('href="/', 'href="').replace('src="/', 'src="')
        (site / name).write_text(text, "utf8")
    shutil.copytree(ROOT / "demo" / "voice", site / "voice", ignore=shutil.ignore_patterns("*.md"))
    for name in (*guide.IMAGES, "cover.png"):
        shutil.copy(ROOT / "docs" / name, site / name)
    recorded = json.loads((site / "voice" / "lines.json").read_text("utf8"))
    for line in sorted(spoken(demo) - set(recorded)):
        print("no sample recording, the browser voice reads it:", line)
    print("site/", sum(p.stat().st_size for p in site.rglob("*")) // 1024, "KB")


if __name__ == "__main__":
    main()
