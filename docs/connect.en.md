# For developers

[中文](connect.md) · [Full manual](manual.en.md) · [Home](../README.md)

## Hex Coach · 01

Use a virtual environment on Windows x64 with Python 3.11 or 3.13. The second command runs an offline check. Only the last one starts the coach.

```powershell
python -m pip install -r requirements-hex.txt
python -I -B -X utf8 tools/check_hex.py
python run.py --hex
```

`hex/lol_coach_pro_v3.py` serves requests and manages queues. The UI is `hex/coach_v3/ui.html`. Card recognition lives in `card_reader.py`, conversations in `match_chat.py` and `conversation_link.py`, and playback, devices and speech consent in `hex/voice_v2`. Source users can run `python tools/build_dictation.py` to build the optional Windows dictation helper. Packaging builds its own copy. Review [capture and fees](manual.en.md) before testing live.

## Bilingual workbench · 05

The core is Python 3.10+ and the standard library. The page is plain HTML, CSS and JavaScript without a build step.

```sh
python run.py --studio                             # the workbench
python -B -m unittest discover -s tests -v         # all tests, no game or GPU needed
node --check web/app.js && node --check web/words.js && node --check web/prep.js
```

## Develop without launching League

```sh
python run.py --simulate 2998                      # terminal 1: a fake Live Client Data API
python run.py --lol-url http://127.0.0.1:2998      # terminal 2: the workbench, choose "My LoL match"
```

The simulator is useful for **any** League tool that reads this API. It serves a scripted two-minute version of a 25-minute match with a death, a multikill, objectives and a `GameEnd` event:

| Path | Content |
| --- | --- |
| `/liveclientdata/allgamedata` | Everything |
| `/liveclientdata/activeplayer` | The local player |
| `/liveclientdata/playerlist` | All ten players |
| `/liveclientdata/eventdata` | Events so far |
| `/liveclientdata/gamestats` | Mode, map and clock |

It uses plain HTTP on loopback, while the game uses HTTPS with Riot's own certificate. Item, rune and spell details are left empty. Edit `SCENES` in `studio/sim.py` to script another match.

## How the live coach is built

| File | Responsibility |
| --- | --- |
| `studio/lol.py` | Reads the API, checks Riot's root certificate, **drops all player names** |
| `studio/tracker.py` | Follows one match, chooses cues, counts what the review needs |
| `studio/cues.py` | Every sentence in Chinese and English, with priority and waiting time |
| `studio/session.py` | Background polling, the demo, match end |
| `studio/shop.py` | Adds up one shopping trip from the player's own list and gold, downloads prices |
| `studio/notes.py` | Detailed notes, and the local model's part on a second thread |
| `studio/review.py` | Reviews, habit selection, comparison |
| `studio/live.py` | Custom JSON feed and the local model |
| `studio/voice.py`, `moods.py`, `speech_text.py` | Voices, moods and Chinese pronunciation |
| `studio/prep.py`, `setup_prep.py` | "Prepare a voice": installing, one job at a time, saving a character |
| `studio/prep_worker.py`, `prep_net.py` | Run in a separate Python: read the file, remove music and echo, cut clips |
| `web/words.js` | Interface text in both languages |

**Adding a cue** takes three steps: add the sentence to `CUES`, add its condition to `tracker.py`, describe it in `tools/build_docs.py` and run that script. A test makes sure that each cue offers a choice and exists in both languages.

**Rules for cues.** Use only what the player can already see. Offer options and never dictate. No enemy cooldowns, win rates or skill ratings. See [Riot's policy](https://developer.riotgames.com/docs/lol).

## Custom feed

For other games or your own tools. Replace a UTF-8 JSON file at least every 10 seconds, at most 8192 bytes, then start with `--feed`.

```sh
python examples/replay.py                          # writes fictional data for two minutes
python run.py --feed frame.json
```

```json
{"clock":"08:21","level":9,"hp":72,"allies":2,"enemies":3,"combat":true,"unspent":false}
```

- `clock` is match time as mm:ss, `hp` a whole percentage.
- `allies` counts nearby allies without the player. `enemies` counts nearby enemies the player can see.
- `combat` means a fight is going on. `unspent` means a skill point is available.
- Write to a temporary file and rename it, so the reader never sees half a document.

## Voice service

The workbench calls a local service on port 9886. The included adapter for IndexTTS 2.5 implements it, and you can write your own.

`GET /health` returns `ok`, `loaded` and `ckpt_exists`, all true. `POST /tts` receives JSON and returns one PCM WAV:

```json
{"text":"Good game.","lang":"EN","spk_audio_prompt":"/local/voices/actor/A.wav","mood":"gentle","emo_alpha":0.72,"duration_factor":1.04,"emo_audio_prompt":"/local/emo_clips/actor/gentle.wav","seed":2026}
```

`lang` is `ZH` or `EN`. `emo_audio_prompt` and `seed` are optional. Paths are resolved by the workbench, never taken from the browser.

## Security model

- Servers bind to 127.0.0.1 only. Requests need the right `Host`, `Origin` and a token that changes at every start.
- `--lol-url` accepts loopback addresses only.
- The game's certificate is checked against Riot's published root. If it is not recognised, reading continues and the page says so. The request carries no secret.
- Optional downloads for the voice engine are pinned to fixed versions, and the installer and source archives are checked by SHA-256.

## Existing companion coach

`--bridge` connects to a separate, private side-screen coach on port 9884. It is not part of this project and new users do not need it.
