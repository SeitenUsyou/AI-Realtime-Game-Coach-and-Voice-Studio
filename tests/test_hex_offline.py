"""The ARAM view must work without a stats database or real player records."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
HEX = ROOT / "hex"
PAGE = (HEX / "coach_v3/ui.html").read_text("utf8")


class PublicHex(unittest.TestCase):
    def test_no_private_release_payload(self):
        allowed = {".py", ".html", ".cs", ".md"}
        public_json = {"coach_v3/" + name + ".json" for name in ("game_data", "watch", "guides")}
        for file in HEX.rglob("*"):
            if file.is_dir() or "__pycache__" in file.parts:
                continue
            name = file.relative_to(HEX).as_posix()
            if name in ("voice_v2/CoachDictation.exe", "voice_v2/CoachDictation.sha256"):
                continue
            self.assertTrue(file.suffix in allowed or name in public_json, name)
        cards = sorted((HEX / "coach_v3/role_cards").glob("*.md"))
        self.assertEqual(len(cards), 7)
        for n, file in enumerate(cards, 1):
            self.assertTrue(file.name.startswith(f"R{n:02}-"))
        self.assertNotIn("allow_fallback", PAGE)
        self.assertIn("默认发送游戏窗口原图", PAGE)

    @unittest.skipUnless(shutil.which("node"), "node is required for the DOM fixture")
    def test_render_without_ranking_and_require_explicit_choice(self):
        js = PAGE.split("<script>", 1)[1].split("</script>", 1)[0]
        subprocess.run(["node", "--check", "-"], input=js.encode("utf8"), check=True)
        source = js[js.index("function hexBox("):js.index("function mapArt()")]
        fixture = """
const assert = require('node:assert/strict');
const text = x => JSON.stringify(x);
const glyph = x => x;
const keyed = x => x;
const deepAug = () => null;
const clicks = [];
function h(tag, props, ...kids) {
  if (props?.on?.click) clicks.push(props.on.click);
  return {tag, kids};
}
let calls = [];
async function api(url) { calls.push(url); return {ok:true}; }
const last = {};
""" + source + """
const d = {live:{mode:"KIWI"}, cfg:{bridge_enabled:false}, hex:{rows:{}, book:[], lean:[]}};
assert.ok(hexBox(d));
const buttons = ['Left','Center','Right'].map(name=>({name}));
d.hex.book = [{cards:buttons,revision:'visible',clock:'00:27',sure:false}];
const view = text(hexBox(d));
for (const c of buttons) assert.ok(view.includes(c.name));
assert.equal(calls.length,0);
assert.equal(clicks.length,3);
assert.equal(hexBox({...d,hex:{}}),null);
clicks[1]({currentTarget:{}}).then(()=>{
  assert.deepEqual(calls, ['/api/aug/0/1?revision=visible']);
}).catch(e=>{console.error(e);process.exitCode=1;});
"""
        subprocess.run(["node", "-"], input=fixture.encode("utf8"), check=True)

    def test_offline_hero_data(self):
        data = json.loads((HEX / "coach_v3/game_data.json").read_text("utf8"))
        self.assertGreaterEqual(len(data["champs"]), 170)
        self.assertIn("Vladimir", data["champs"])
        self.assertIn("弹球", data["augments"])


if __name__ == "__main__":
    unittest.main()
