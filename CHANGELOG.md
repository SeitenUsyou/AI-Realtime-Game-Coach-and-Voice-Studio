# Changelog

## Unreleased

- The web demo now speaks with three sample coach voices in English and Chinese. Pick one and listen. 网页演示新增三个教练声音，可以直接试听。
- Fixed: the sample match showed a Chinese champion name in English.

## 0.2.0

**The coach can now follow a real League of Legends match.** Before this version the public build played a demo, and real matches needed a separate data source.

- **Live matches.** Choose "My LoL match". The program reads the local Live Client Data API that the game itself serves, once a second. Player names are dropped on arrival.
- **One habit per match.** The review after a match picks one thing to practise, the next match starts with a reminder, and the comparison shows whether the number changed.
- **English and Chinese** for the interface, cues, reviews, guides and Windows voices.
- **Every cue explained.** A 15-section manual lists all pages, buttons and cues, with the condition for each cue.
- **A simulator for developers.** `python run.py --simulate 2998` serves a scripted match in the shape of the Live Client Data API, for any League tool.
- **A demo in the browser**, with nothing to download.
- Cues now state a fact and offer two options, in line with Riot's policy. Enemy cooldown timers, augment win rates and skill ratings are left out on purpose.
- New logo, cover and interface, all original work under MIT. The earlier illustration was removed, see ARTWORK.md.

**0.2.0 中文说明**

- **能接真实对局了。** 选「我的 LOL 对局」，读取游戏自己提供的本机接口。之前的公开版只能放演示，真实对局要另外准备数据源。
- **一局只练一件事。** 复盘挑一个习惯，下一局开头提醒，打完对比有没有进步。
- **中英文都支持。** 新增 15 章完整说明书，逐条写明每句提醒的出现条件。
- **新增网页版演示和开发者用的对局模拟器。**
- 提示改为「说明事实，给两个选择」，符合 Riot 的规定。标志、封面和界面换成原创内容。

## 0.1.3

- Highlighted League of Legends as the current focus. Added an illustrated offline guide for first-time users.

## 0.1.2

- Put AI娘 in the project, app, console, guide and release titles. Updated the Windows console encoding.

## 0.1.1

- Added a portable Windows starter kit, in-app help, Chinese WinRT voices and a setup guide.
- Added opt-in IndexTTS 2.5 installation, a local adapter and an optional Ollama launcher.
- Updated the five-character illustration. See ARTWORK.md for credits and separate terms.

- Added a live voice selector linked to the recording studio.
- Simplified the main view and updated the screenshots.

## 0.1.0

First public integration of the game coach and voice workbench.

- Added a live feed, a fictional match replay, a local Coach v3 connector and an optional Ollama client.
- Adapted the earlier coach's speech scheduling and the voice companion's Chinese pronunciation and mood routing.
- Added post-match import, two in-memory takes and WAV export.
- Kept the original private game client, voice recordings, model files and match history outside the release.

首次公开版沿用已有教练的播报控制和语音伴侣的语气匹配、中文读音模块。旧项目的内部版本号与开源版本号分开维护。
