# Notes for coding agents

- Python 3.10+, standard library only at run time. Plain JavaScript, no build step. Keep it that way.
- Test: `python -B -X utf8 -m unittest discover -s tests` and `node --check web/app.js web/words.js`.
- Try it without the game: `python run.py --simulate 2998` and `python run.py --lol-url http://127.0.0.1:2998 --no-browser`.
- Text exists in Chinese and English: `studio/cues.py`, `studio/i18n.py`, `web/words.js`, `docs/*.md` with `docs/*.en.md`. Change both.
- After editing cues run `python tools/build_docs.py`.
- Hard limits: only the Live Client Data API as game source, no memory reading, screen capture or input, no enemy cooldowns, augment win rates or skill ratings, two options per cue. See CONTRIBUTING.md.
- Never commit player names, real match data, recordings, keys or personal paths.
- A release happens when `VERSION` changes on `main`. `studio/__init__.py` and `CHANGELOG.md` must match.
