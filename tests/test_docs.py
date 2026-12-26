"""Links, anchors and pictures in the documentation must exist, and private details must not."""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), *(ROOT / "demo").rglob("*.md"), *(ROOT / ".github").rglob("*.md")]


def anchors(page):
    """The ids GitHub gives to headings: lower case, punctuation dropped, spaces to hyphens."""
    heads = re.findall(r"^#{1,6} (.+)$", re.sub(r"```.*?```", "", page.read_text("utf8"), flags=re.S), re.M)
    return {re.sub(r"[^\w\- ]", "", re.sub(r"[*`]", "", h).lower()).strip().replace(" ", "-") for h in heads}


class DocsTest(unittest.TestCase):
    def test_links_point_somewhere(self):
        for page in PAGES:
            text = re.sub(r"```.*?```", "", page.read_text("utf8"), flags=re.S)
            for link in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text):
                if re.match(r"[a-z]+:", link):
                    continue
                name, _, anchor = link.partition("#")
                target = page.parent / name if name else page
                with self.subTest(page=page.name, link=link):
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target))

    def test_both_languages_cover_the_same_sections(self):
        for zh, en in (("README.zh-CN.md", "README.md"), ("docs/manual.md", "docs/manual.en.md"), ("docs/connect.md", "docs/connect.en.md")):
            count = lambda name: [len(m) for m in re.findall(r"^(#{2,4}) ", (ROOT / name).read_text("utf8"), re.M)]
            self.assertEqual(count(zh), count(en), zh)

    def test_sample_voices_are_complete(self):
        folder = ROOT / "demo" / "voice"
        lines = json.loads((folder / "lines.json").read_text("utf8"))
        clips = {f"{voice}-{clip}.mp3" for voice in ("neko", "sweet", "calm") for clip in lines.values()}
        clips |= {f"material-{lang}-{side}.mp3" for lang in ("zh", "en") for side in ("before", "after")}
        self.assertEqual({p.name for p in folder.glob("*.mp3")}, clips)

    def test_nothing_private_is_published(self):
        try:
            names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout")
        secret = re.compile(r"[A-Za-z]:\\Users\\(?!Public)\w|/home/\w+/|AIza[\w-]{20}|sk-[A-Za-z0-9]{20}|gh[pousr]_\w{20}|BEGIN [A-Z ]*PRIVATE KEY"
                            r"|[\w.+-]+@(?!users\.noreply|example)[\w-]+\.(?:com|net|org|jp|cn)\b")
        for name in filter(None, names):
            path = ROOT / name
            if path.suffix in {".jpg", ".png", ".gif", ".pem", ".mp3"} or not path.is_file() or path == Path(__file__).resolve():
                continue
            self.assertIsNone(secret.search(path.read_text("utf8", "replace")), name)


if __name__ == "__main__":
    unittest.main()
