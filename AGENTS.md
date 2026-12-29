# Notes for coding agents

- The legacy workbench uses Python 3.10+ and the standard library at run time. The one exception is `studio/prep_worker.py` with `prep_net.py`: they run in a separate, optional Python that has PyTorch, PyAV and NumPy. Never import them from the program. Plain JavaScript, no build step. Keep it that way.
- Test: `python -B -X utf8 -m unittest discover -s tests` and `node --check` on each file in `web/*.js`.
- Try it without the game: `python run.py --simulate 2998` and `python run.py --lol-url http://127.0.0.1:2998 --no-browser`.
- Workbench text exists in Chinese and English: `studio/cues.py`, `studio/i18n.py`, `web/words.js`, `docs/*.md` with `docs/*.en.md`. Change both.
- After editing cues run `python tools/build_docs.py`.
- Protect the local-only defaults. No memory reading, game inputs, enemy cooldowns, win rates or scouting. Workbench cues offer two options and the workbench never captures. Hex can capture the visible game window. Keep its image notice visible, AI opt-in, and manual selection confirmation separate from recognition. See CONTRIBUTING.md.
- For Windows Hex use requirements-hex.txt, run python -I -B -X utf8 tools/check_hex.py, and test both packaged launchers. Keep all real credentials, runtime folders and private role cards outside the build.
- Never commit player names, real match data, recordings, keys or personal paths.
- A release happens when `VERSION` changes on `main`. `studio/__init__.py` and `CHANGELOG.md` must match.
