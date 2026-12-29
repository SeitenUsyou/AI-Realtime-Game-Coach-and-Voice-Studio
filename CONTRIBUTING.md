# Contributing · 参与开发

Thank you for taking a look. Bug reports, better wording and match feedback help just as much as code. Issues in English or Chinese are both fine.

## Good first contributions

- **Tell us about a real match.** Did the coach speak at the right moment? Use the "Match feedback" form.
- **Improve a sentence.** Workbench cues are in [`studio/cues.py`](studio/cues.py), in both languages, side by side.
- **Suggest a cue or a habit.** Use the "Cue idea" form and say what the player can see at that moment.

## Set up

The workbench and unit tests need only Python 3.10+. For Hex development on Windows x64, use Python 3.11 or 3.13 in an isolated environment. Install dependencies with `python -m pip install -r requirements-hex.txt`, then run `python -I -B -X utf8 tools/check_hex.py` for the offline checks.

```sh
python run.py --simulate 2998                      # terminal 1: a scripted match
python run.py --lol-url http://127.0.0.1:2998      # terminal 2: the workbench, choose "My LoL match"
python -B -m unittest discover -s tests -v         # tests, no game or GPU needed
node --check web/app.js
```

If you change the material tool (`studio/prep*.py`), also run `python tools/check_prep.py`. It installs the optional runtime in a temporary folder, downloads about 2 GB and cleans a sample. The same check runs on Windows for each pull request that touches these files.

The [developer page](docs/connect.en.md) explains how the parts fit together and how to add a cue.

## Rules that keep players safe

1. Only use what the player can already see. Use the Live Client Data API and local reference data. Only Hex supports capture of the visible game window.
2. No memory reading, full-desktop fallback, injected code or simulated input. Keep image scope visible, AI opt-in, and the workbench capture-free.
3. No enemy cooldown timers, augment win rates, skill ratings or hidden-player lookups. Riot's [policy](https://developer.riotgames.com/docs/lol) does not allow them.
4. A workbench cue states a fact and offers two options. It never gives an order. A test checks this.
5. Services listen on this computer only.
6. Never commit recordings, real match data, player names, keys, tokens or model files. Use invented data in issues and tests.

## Pull requests

Keep each one about a single change, add or adjust a test, and update both languages when text changes. If you change a cue, run `python tools/build_docs.py` so that the manuals match. By contributing you agree to publish your work under the [MIT license](LICENSE).

AI-assisted contributions are welcome. Please test them yourself and say what you checked.

---

## 中文

欢迎提问题、改文案、说说实战感受，这些和写代码一样有用。

- **最需要的是真实对局的反馈**：提醒出现得及时吗？有没有说错？请用「对局反馈」表单。
- 所有提示都在 [`studio/cues.py`](studio/cues.py)，中英文写在一起，改一句就能提交。
- 开发时不用开游戏，用上面的模拟器命令就行。结构说明见[开发者说明](docs/connect.md)。
- 请守住上面六条规则：只用玩家看得到的信息，不读内存、不模拟操作，不推算敌方冷却，海斗仅允许截取可见的游戏窗口并提示外发范围，双语工作台不截屏且每句提醒给两个选择，不提交录音、真实战绩、别人的名字和密钥。
- 改了「处理素材」（`studio/prep*.py`）请另外运行 `python tools/check_prep.py`。它会下载约 2 GB，在临时文件夹里装好工具并处理一段示例。
- 改了文字请同时改两种语言，改了提示请运行 `python tools/build_docs.py`。
