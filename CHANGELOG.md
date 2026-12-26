# Changelog

## 0.3.0

**Prepare a voice.** Turn your own recording or video into a character voice: the Voice studio removes background music and echo, cuts reference clips and saves the one you choose.

- Two open models do the work on your own computer. They are downloaded only when you ask for it, about 1.9 GB if the character engine is installed.
- Compare every clip before and after, then save it as a reference or as a mood clip. No files to rename or move.
- New lessons with a picture in the beginner guide and in section 8 of the manual, including which material works and which does not.
- The web demo has a before and after sample.
- The web demo now speaks with three sample coach voices in English and Chinese. Pick one and listen. 网页演示新增三个教练声音，可以直接试听。
- Fixed: the sample match showed a Chinese champion name in English.

**0.3.0 中文说明**

- **新增「处理素材」。** 在「角色配音」里放进自己的录音或视频，去掉背景音乐和回声，切成参考音，听过再保存成角色，不用自己改名和搬文件。
- 两个开源模型都在自己电脑上运行，点了安装才会下载。装过角色引擎的话约 1.9 GB。
- 图文教程和说明书第 8 节新增一步一步的做法，也写明哪些素材效果好，哪些做不到。
- 网页演示可以听处理前后的对比。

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
