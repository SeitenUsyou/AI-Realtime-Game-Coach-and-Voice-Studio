<p align="right"><b>English</b> · <a href="README.zh-CN.md">中文</a></p>

<p align="center"><img src="web/mark.svg" width="88" alt="Logo: an orange cat with a headset"></p>

<h1 align="center">AI Realtime Game Coach &amp; Voice Studio</h1>

<p align="center"><b>One short cue in your headset. The reason on a second screen. One habit for the next match.</b><br>
A free, open-source League of Legends coach for new and returning players. Runs locally on Windows in English and Chinese.</p>

<p align="center">
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/actions/workflows/check.yml"><img src="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/actions/workflows/check.yml/badge.svg" alt="Tests"></a>
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest"><img src="https://img.shields.io/github/v/release/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio" alt="Latest release"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
</p>

<p align="center">
<a href="https://seitenusyou.github.io/AI-Realtime-Game-Coach-and-Voice-Studio/?lang=en"><b>▶ Try it in your browser</b></a> ·
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach-Windows.zip"><b>Download for Windows</b></a> ·
<a href="docs/start.en.md">Beginner guide</a> ·
<a href="docs/manual.en.md">Full manual</a>
</p>
<p align="center">The browser demo uses a simulated match and three AI-generated sample voices. Download the Windows app to follow your own match.</p>

After years of playing shooters, I came back to MOBAs for the first time in nearly a decade. I got flamed in my first game. What I wanted was a patient teammate who could give me one timely hint and explain it when I had a second to look. That was the idea behind this coach.

Open **Audio output** to choose speech, bubbles, beeps or text only. Test your headset first, or pick a short alert if you prefer to hear more of the game. When you play, the coach checks the match again before speaking and drops a cue if its moment has passed.

![The coach following a simulated match](docs/demo.en.gif)

## What it does

| When | What you get |
| --- | --- |
| **During a match** | Spoken cues at key moments: "They are 3 players down. This is a window." The screen adds two options and leaves the choice to you |
| **When you shop** | What your gold buys from the items **you** chose, and how much is missing for the next one |
| **When you want more detail** | A longer written note at key moments. It is shown, never read aloud, and you can hold it or go back |
| **After a match** | An automatic review built from your own numbers. It ends with **one** habit for next time |
| **When the next match starts** | A reminder of that habit, and afterwards a comparison: did the number improve? |
| **Any time** | A voice studio: record a line in two versions, compare them, download the WAV |

- **Free, and nothing to sign up for.** No account, API key, ads or analytics.
- **No language model required.** Cues and reviews come from written rules, and the manual lists [every one of them](docs/manual.en.md#4-when-the-coach-speaks). A local model through Ollama is optional.
- **English and Chinese**, on screen and in the voice.
- **Your own character voice**, if you like: an optional local engine speaks from recordings you have the right to use. Music or echo in the recording? [Prepare a voice](docs/manual.en.md#preparing-material-removing-music-and-echo) removes both and cuts the clips for you.

## Start in one minute

1. Download [AI-Game-Coach-Windows.zip](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach-Windows.zip) and extract everything.
2. Double-click `01-打开工作台.cmd`. Your browser opens the workbench. Press **EN** at the top right if you want English.
3. Open **Audio output**, lower the volume, choose your output and press **Test chime**. Check which device you hear it on, then press **Close**.
4. Press **Turn voice on** or **Turn alerts on** to try the simulated match. Text only works right away. When you are ready, switch to **My LoL match**.

The program is not code-signed yet, so Windows may show a warning. Each release lists SHA-256 checksums.

<details><summary><b>Run from source instead</b> (Python 3.10+, no packages to install)</summary>

```sh
git clone https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio.git
cd AI-Realtime-Game-Coach-and-Voice-Studio
python run.py
```

</details>

## One habit at a time

Most reviews list ten mistakes, and nobody can work on ten things at once. This coach picks one habit that your last match showed most clearly, for example *spend your gold before you reach 3000*. You can choose another.

| Review after a match | Voice studio |
| --- | --- |
| ![Review page](docs/review.en.jpg) | ![Voice studio](docs/voice.en.jpg) |

## How it works

```mermaid
flowchart LR
  A[League match] -- official local API<br>once a second --> B[Player names removed]
  B --> C[Written rules<br>choose the moment]
  C --> D[Voice and explanation]
  C -- match ends --> E[Review]
  E --> F[One habit]
  F -- next match --> C
```

The web demo uses scenes built from fictional match data. The Windows app applies the same rules to local live data. Rendering a voice or selecting an output can take time. The app checks the match, cue ID and relevant game state again before playback. A live League cue has at most eight seconds to start.

## Fair play and privacy

- It reads only the [Live Client Data API](https://developer.riotgames.com/docs/lol) that League of Legends itself serves on your PC during a match.
- **No memory reading, screen capture, code injection or simulated input.**
- **Left out on purpose, following Riot's policy:** enemy ultimate and Flash timers, augment win rates, skill ratings, and revealing hidden players.
- Player names are dropped as soon as the data arrives. Match summaries, playback volume and output selection stay in your browser.
- The public build excludes private voices, character profiles and credentials. Use your own recordings or ones you have permission to use.

Details: [where data goes](docs/manual.en.md#12-where-data-goes) and [Riot's rules](docs/manual.en.md#13-riots-rules-and-account-safety).

## Documentation

| I want to | Read |
| --- | --- |
| Get going, with pictures | [Beginner guide](docs/start.en.md) |
| Know every page, button and cue | [Full manual](docs/manual.en.md) |
| Build on it or connect my own data | [For developers](docs/connect.en.md) |
| See what changed | [Changelog](CHANGELOG.md) |
| Help out | [Contributing](CONTRIBUTING.md) |

## For people who build League tools

Testing against the Live Client Data API normally means starting a match. This repository includes a small simulator that works with **any** tool:

```sh
python run.py --simulate 2998
curl http://127.0.0.1:2998/liveclientdata/allgamedata
```

It plays a scripted match with a death, a multikill, objectives and a game end, using invented champions. [More about the simulator](docs/connect.en.md#develop-without-launching-league).

## Status

An early project, maintained by one person with AI assistance.

| Part | Checked with |
| --- | --- |
| Reading a match | Riot's published sample data and the built-in simulator. **Reports from real matches are very welcome** |
| Cues, reviews, habits | Automated tests on Linux and Windows |
| What your gold buys, detailed notes | Riot's item list 16.24.1, the simulator and automated tests. Not yet a real match |
| Windows voices, packaged program | Automated build and start-up test on Windows |
| Audio routing and cue timing | Simulated output changes, missing devices, delayed speech and match changes. Use **Test chime** to check your actual device |
| Character voice engine | Optional. Needs an NVIDIA GPU and a separate download |
| Prepare a voice | Tried on one Windows PC with an RTX 4090 and on Linux without a graphics card. Optional download |

Next: feedback from real matches, better wording of cues, more habits. TFT and other games are not supported today. Ideas and bug reports go to [Issues](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/issues), in English or Chinese.

## License

Code, logo and pictures are [MIT](LICENSE). See [ARTWORK.md](ARTWORK.md) for earlier releases. The optional voice engine and the models of "Prepare a voice" are downloaded from their authors and [keep their own licenses](docs/manual.en.md#8-using-your-own-character-voice).

AI Realtime Game Coach & Voice Studio isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
