# Changelog

## 0.6.1

- 各角色的局内和局外目标分别保存。局外面板顶部可切换角色。发现旧版重复绑定时会提示换目标，保留原对话。等级变化改为一句短提醒。
- Each character now has distinct match and lobby targets. Switch characters at the top of the lobby panel. Overlapping older bindings pause until resolved. No chat is deleted. Level cues now fit in one sentence.

- 海斗 3.8.2 r12.2 统一了「敌方技能与个人难点」开关。关闭后，等级差、装备变化和复活提醒一并停止。已经排队的内容会在合成和播放前检查对局、目标和当前状态。主动提问或比较强化优先。副屏仍保留配合建议。
- Hex Coach r12.2 now applies the enemy-alert switch to level, equipment and respawn reminders. Before synthesis and playback, the coach rechecks the match, the target and the condition behind each message. Questions and card comparisons take priority. On-screen guidance stays available.

## 0.6.0

**海斗副屏成为 Windows 默认入口。** 全部解压，双击 01 进入中文海斗，双击 05 打开双语模拟和配音工作台。无需登录即可用 F7 在本机识别强化，核对后手动确认或撤销。未加入排位陪练。

- 新增开局配合简报、个人难点标记和针对技能的应对提示。局内、局外绑定的 Codex 对话可分别选模型和推理强度。
- 公开版基于 3.8.2 r12。F6 提问、F7 读牌、F8 开关语音。可选局内和局外专用对话、事件复盘、角色语音与透明字幕。Codex 可以保持连接或等待原对话释放，等待不会重发旧问题。
- **首次启动 AI 回答、自动提问和留图都关闭。F7 需要截取游戏窗口。开启 AI 后默认发送原分辨率游戏窗口，画面可能含昵称和聊天。** 可在「设置 → 截图与显示」切换到不发图。
- 账号和付费服务自备。只保存密钥不会开启计费。首次确认后可记住当前角色的普通播报授权，重启后沿用，换角色失效。安装包不含私人角色、声线、模型权重、密钥或历史对话。

**Windows now opens the Chinese Hex Coach by default.** Extract the ZIP. Launch 01 for ARAM Mayhem or 05 for the English and Chinese simulator and voice workbench. Ranked coaching is excluded.

- Added a local roster briefing, matchup tips, persistent skill flags and separate Codex model and reasoning choices per room.
- Built from 3.8.2 r12. F6 asks the coach, F7 reads cards locally without sign-in, F8 toggles audio. Confirm or undo a pick manually. Optional features include separate chats, event reviews, speech and captions. Codex can keep or wait for the original thread without replaying stale questions.
- **AI replies, automatic questions and screenshot retention start off. F7 requires game-window capture. Once AI is on, the default image setting sends native-resolution game-window screenshots that may include names or chat.** Choose no images in 设置 → 截图与显示.
- Bring your own accounts. External services may charge. Saving a key alone never enables paid speech. Explicit speech consent can be remembered until a role change. Private roles, voice samples, weights, keys and conversation history are excluded.

## 0.5.0

**Choose what you hear and where you hear it.**

- Open **Audio output** in the live coach or Voice studio. Use speech, bubbles, beeps or text only. Alerts and text skip live speech synthesis.
- Set the workbench volume, test a chime and choose an output where the browser supports it. A missing selected device stops playback. Speech from the browser needs the system default.
- Live League cues expire after eight seconds at most. The workbench checks the match again before playing. Switching sources or losing a relevant condition cancels old audio.
- Both takes and material previews use the same output. Replaying at a lower volume leaves the downloaded file unchanged.

**0.5.0 中文说明**

- 在实时教练或配音台打开「声音与设备」，可选语音、泡泡音、哔哔音或仅文字。提示音和仅文字模式会跳过实时语音合成。
- 单独调工作台音量，试听并指定浏览器允许使用的输出设备。指定设备失联时暂停出声。浏览器朗读只能使用系统默认出口。
- 实战播报的开口期限最长 8 秒。播放前再次核对对局，切换来源或关键条件失效会取消旧提示。
- A/B 录音重播、素材试听也共用所选输出。调低试听音量不改变下载的文件。

## 0.4.0

**What your gold buys, and detailed notes.** Two panels beside the spoken cue. The voice works as before and never waits for them.

- **What your gold buys.** Choose up to 6 items per champion. The page adds up what you can buy now, part by part, and how much is missing for the next item. It counts the parts you own. It never recommends a build.
- Item prices come from Riot's Data Dragon and are downloaded only when you press the button.
- **Detailed notes.** When you die, reach level 6, 11 or 16, or a large objective falls, a longer note explains the state of the match, what changed and two ways to go on.
- Hold a note to read it in peace, go back to earlier ones, or open the notes of your last 20 matches on the Review page.
- With a local Ollama model, the model adds its own part to the note on a second thread, so a slow answer never delays the voice.
- The simulator now gives the player items, so other tools can test shopping logic as well.

**0.4.0 中文说明**

- **手上的钱够买什么。** 先给每个英雄选好最多 6 件想出的装备，页面会按金币算出这一趟能买哪几件、离下一件还差多少，身上的小件会抵价。只算钱，不推荐出装。
- 装备价格来自 Riot 官方的 Data Dragon，点了按钮才下载。
- **详细笔记。** 阵亡、到 6 / 11 / 16 级、大型目标被拿下时写一篇详细的：局势、变化、接下来的两种做法。只显示，不朗读。
- **可以停住慢慢看，也可以往回翻。** 最近 20 局的笔记保存在「赛后复盘」页。
- 接了本地 Ollama 模型时，由它在后台再补一段，写得慢也不影响播报。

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
