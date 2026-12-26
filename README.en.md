![Real-time game coaching and voice studio](docs/cover.jpg)

# AI娘 · AI Real-time Game Coach and Voice Studio

[中文](README.md) · [Download source](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/archive/refs/heads/main.zip) · [MIT code](LICENSE) · [Artwork credits and separate terms](ARTWORK.md)

## Learn League of Legends as you play, with live voice coaching from AI娘

With an authorized feed and voice enabled, hear a short cue when a fight turns into a 2v3, check the reason on screen, then practice one adjustment next match. **Currently focused on League of Legends (LoL).** The default session is a simulation. A live session requires a separate authorized feed.

Turn a live coaching cue or post-match note into a line of character dialogue. Try two deliveries, replay both takes and save the one you like as a WAV. The workbench runs on localhost. Its interface and coaching text are primarily in Chinese.

## Run

On Windows x64, download **AI-Game-Coach-Windows.zip** from the [releases page](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest). Extract it and run 01. No Python installation is needed for the core app. Use 02 to install optional IndexTTS 2.5 and 03 to start it. That path requires internet, an NVIDIA GPU and separate model terms. Use 04 after installing Ollama for optional local AI. See the [Chinese guide](docs/start.md). The executable is unsigned. Compare its SHA-256 checksum with the attached file.

Use Python 3.10+ and run `python run.py` in the extracted folder. Windows users can double-click `start.cmd`. The core has no pip dependencies. Open [the local page](http://127.0.0.1:9897/) and keep the console running.

The built-in match is fictional. Start with **实时教练** (Live), choose **下一幕** (Next scene), then **送到配音台** (Send to studio). Under **角色配音** (Voice), record A and B. Use **赛后复盘** (Review) to import a [sample summary](examples/match.json). The offline coach uses deterministic rules. Generative AI is optional.

![Simulated game session](docs/live.jpg)

## Local adapters

- **Game feed.** Run `python examples/replay.py` and, in another terminal in the same directory, `python run.py --feed frame.json`. The example emits fictional events for two minutes. For real sessions supply your own authorized game data in [this format](examples/live.json). Each update replaces the previous file. Data older than ten seconds is rejected.
- **AI.** Supply `--model NAME` to use a local Ollama model supporting JSON chat on port 11434. Requests are manual. Use only a local model if you need offline processing.
- **Voices.** On Windows, export with an installed WinRT or SAPI voice. Try English text if your system has no Chinese voice. Local browser voices support preview only. For character speech, use `--assets PATH`, authorized WAV references under `voices/actor/A.wav`, and a compatible loopback service on port 9886. The [wire format](docs/connect.md) describes the required adapter. No samples or model files are included.
- **Existing Coach v3.** The optional `--bridge` connects to an existing local companion on port 9884. It can show the current cue, import a completed match and, after confirmation, sync four voice parameters. The private client is separate from this release.

![Two Windows voice takes](docs/voice.jpg)

The workbench retains settings in browser storage and takes in page memory. Local services can have their own logs and external connections. Use only permitted data sources and voices. See [contributing](CONTRIBUTING.md), [changes](CHANGELOG.md) and [license](LICENSE).
