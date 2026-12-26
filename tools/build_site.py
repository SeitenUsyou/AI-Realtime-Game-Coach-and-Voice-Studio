"""Build site/: the interface with the simulated match, for GitHub Pages. No server, no data collection."""
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run import Studio  # noqa: E402
from studio import cues, guide, live, sim, __version__  # noqa: E402

ABOUT = ('<meta name="description" content="A free, open-source voice coach for League of Legends. Try the simulated match in your browser.">'
         '<meta property="og:title" content="AI Realtime Game Coach &amp; Voice Studio"><meta property="og:image" content="cover.png">'
         '<script defer src="static.js"></script>')


def record():
    out = dict(status=dict(web=True, version=__version__, keys=live.DEFAULT_KEYS, winVoices={}, voices=[], bridge=False, connected=False,
                           engine=False, feed=False, model=None, windows=False, banner=False, habits={}),
               frames={}, starts={}, reviews={}, sample=None)
    for lang in ("zh", "en"):
        app = Studio(ROOT)
        ask = lambda name, **body: app.api(name, dict(body, lang=lang))
        out["status"]["habits"][lang] = {key: cues.habit(key, lang) for key in cues.HABITS}
        out["frames"][lang] = [ask("live", mode="demo", step=step) for step in range(sim.LENGTH)]
        out["starts"][lang] = {key: dict(zip(("line", "why"), cues.say("start_habit", lang, habit=cues.habit(key, lang)))) for key in cues.HABITS}
        out["sample"] = ask("sample")
        out["reviews"][lang] = [ask("review", match=m) for m in (out["frames"][lang][-1]["ended"], out["sample"])]
    return out


def main():
    site = ROOT / "site"
    shutil.rmtree(site, ignore_errors=True)
    shutil.copytree(ROOT / "web", site)
    page = (site / "index.html").read_text("utf8").replace("SESSION_TOKEN", "static").replace("<!--STATIC-->", ABOUT)
    (site / "index.html").write_text(page, "utf8")
    (site / "demo.json").write_text(json.dumps(record(), ensure_ascii=False, separators=(",", ":")), "utf8")
    for name, lang in (("guide.html", "zh"), ("guide.en.html", "en")):
        text = guide.render(lang=lang).replace('href="/', 'href="').replace('src="/', 'src="')
        (site / name).write_text(text, "utf8")
    for name in (*guide.IMAGES, "cover.png"):
        shutil.copy(ROOT / "docs" / name, site / name)
    print("site/", sum(p.stat().st_size for p in site.iterdir()) // 1024, "KB")


if __name__ == "__main__":
    main()
