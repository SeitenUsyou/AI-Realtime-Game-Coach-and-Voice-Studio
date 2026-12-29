<p align="right"><a href="README.md">English</a> · <b>中文</b></p>

<p align="center"><img src="web/mark.svg" width="88" alt="标志：戴耳机的橙色小猫"></p>

<h1 align="center">AI 娘 · 英雄联盟实时教练与角色配音工作台</h1>

<p align="center"><b>耳机里听一句提醒，副屏上看原因，下一局只练一件事。</b><br>
给初次上手和重新回到峡谷的玩家。Windows 本机运行，免费开源，支持中文和英文。</p>

<p align="center">
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/actions/workflows/check.yml"><img src="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/actions/workflows/check.yml/badge.svg" alt="自动测试"></a>
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest"><img src="https://img.shields.io/github/v/release/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio" alt="最新版本"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT 许可"></a>
</p>

<p align="center">
<a href="https://seitenusyou.github.io/AI-Realtime-Game-Coach-and-Voice-Studio/?lang=zh"><b>▶ 在浏览器里试玩</b></a> ·
<a href="https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach-Windows.zip"><b>下载 Windows 版</b></a> ·
<a href="docs/start.md">图文教程</a> ·
<a href="docs/manual.md">完整说明书</a>
</p>
<p align="center">网页试玩用模拟对局和三种 AI 合成示例声线。连接自己的对局请下载 Windows 版。</p>

我打了很久的 FPS，隔了近十年再认真玩 MOBA，第一局就因为跟不上节奏挨了骂。当时我很想有个耐心的搭档，在我犹豫时提醒一句，等有空再解释为什么。这就是我做 AI 娘的起点。

在「**声音与设备**」里选语音、泡泡音、哔哔音或仅文字。想听自己的角色就先试听耳机，想把注意力留给游戏就选短提示音。实战中，教练开口前会再核对一次局势，错过时机的提醒就跳过。

![教练跟着一局模拟对局给提示](docs/demo.gif)

## 它能帮你做什么

| 什么时候 | 你会得到什么 |
| --- | --- |
| **打的时候** | 关键时刻听到一句短提醒，比如「对面比我们少 3 个人，现在是个机会。」副屏列出两种选择，由你判断 |
| **买装备时** | 按你自己选好的装备和手上的金币，算出这一趟能买哪几件、离下一件还差多少 |
| **想看细一点** | 关键时刻写一篇详细笔记，只显示不朗读。可以停住慢慢看，也可以往回翻 |
| **打完以后** | 自动用这局的数据写好复盘，最后只留**一件**下局要练的事 |
| **下一局开始** | 先提醒你要练什么，打完再告诉你这个数字有没有变好 |
| **平时** | 用配音台给同一句台词录两版，对比着听，选好再下载 WAV |

- **免费，也不用注册。** 没有账号、密钥、广告和统计。
- **不装大模型也能用。** 提示和复盘来自写好的规则，说明书里[逐条列出](docs/manual.md#4-教练什么时候开口)。想用本机大模型，可以另接 Ollama。
- **中英文都支持**，包括界面和播报。
- **可以换成你自己的角色声音。** 另装本机语音引擎，用你有权使用的录音当参考音。录音里有背景音乐或回声时，[处理素材](docs/manual.md#处理素材去掉背景音乐和回声)会帮你去掉，再切成参考音。

## 一分钟开始

1. 下载 [AI-Game-Coach-Windows.zip](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach-Windows.zip)，右键「全部解压」。
2. 双击 `01-打开工作台.cmd`，浏览器会自动打开工作台。
3. 打开「声音与设备」，先调低音量，选好设备并点「试听提示音」。确认声音来自预期的耳机，再点「关闭」。
4. 点「开启播报」或「开启提示音」试一局模拟对局。仅文字模式会直接显示。准备实战时，切到「我的 LOL 对局」。

程序还没有代码签名，Windows 可能会弹出提醒。每个版本都附有 SHA-256 校验值。不会操作的话，照着[图文教程](docs/start.md)一步一步来。

<details><summary><b>从源码运行</b>（Python 3.10 以上，不用装任何依赖）</summary>

```sh
git clone https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio.git
cd AI-Realtime-Game-Coach-and-Voice-Studio
python run.py
```

</details>

## 一局只练一件事

很多复盘会一口气列出十个错误，看完也记不住。这个教练只从上一局里挑最明显的一件，比如「身上的钱到 3000 之前先花掉」。你也可以自己换一个目标。

| 赛后复盘 | 角色配音 |
| --- | --- |
| ![赛后复盘页面](docs/review.jpg) | ![角色配音页面](docs/voice.jpg) |

## 它是怎么工作的

```mermaid
flowchart LR
  A[LOL 对局] -- 官方本机接口<br>每秒读一次 --> B[去掉所有玩家名字]
  B --> C[按写好的规则<br>挑时机]
  C --> D[声音和屏幕解释]
  C -- 对局结束 --> E[自动复盘]
  E --> F[一件要练的事]
  F -- 下一局 --> C
```

网页演示用虚构数据预先生成场景，Windows 版在本机读取对局。两者共用提示规则。实战里，语音合成和设备切换都可能耗时，教练会检查对局、提示编号和关键状态，最晚在 8 秒后放弃尚未开口的旧提醒。

## 公平和隐私

- 只读取英雄联盟自己在本机提供的 [Live Client Data 接口](https://developer.riotgames.com/docs/lol)，对局进行时才有。
- **不读内存，不截屏，不注入代码，不模拟按键。**
- **按 Riot 的规定特意不做：** 敌方大招和闪现计时、海克斯胜率、水平评分、识别隐藏玩家。
- 玩家名字一读到就丢掉。对局小结、播放音量和设备选择保存在本机浏览器里。
- 公开版不分发私人音色、角色设定或账号。配音请使用自己的声音或已获授权的素材。

详细说明：[数据去了哪里](docs/manual.md#12-数据去了哪里)、[Riot 的规定](docs/manual.md#13-riot-规则和账号安全)。

## 说明文档

| 我想 | 看这份 |
| --- | --- |
| 照着图一步一步用起来 | [图文教程](docs/start.md) |
| 弄清每个页面、每个按钮、每条提示 | [完整说明书](docs/manual.md) |
| 二次开发，或接入自己的数据 | [开发者说明](docs/connect.md) |
| 看每个版本改了什么 | [更新记录](CHANGELOG.md) |
| 一起改进 | [参与开发](CONTRIBUTING.md) |

## 给做 LOL 工具的开发者

平时要测试 Live Client Data 接口，得先开一局游戏。这里附带一个小模拟器，**任何**读取这个接口的工具都能用：

```sh
python run.py --simulate 2998
curl http://127.0.0.1:2998/liveclientdata/allgamedata
```

它会播放一局写好的对局，有阵亡、多杀、资源争夺和对局结束，英雄都是虚构的。[模拟器说明](docs/connect.md#不开游戏也能开发)。

## 现在做到哪一步

项目还很早期，由一个人在 AI 协助下维护。

| 部分 | 用什么检查过 |
| --- | --- |
| 读取对局 | Riot 公布的示例数据和自带模拟器。**很需要真实对局的反馈** |
| 提示、复盘、练习目标 | Linux 和 Windows 上的自动测试 |
| 手上的钱够买什么、详细笔记 | Riot 16.24.1 版的装备表、自带模拟器和自动测试，还没在真实对局里用过 |
| Windows 声音和打包程序 | 在 Windows 上自动构建并试启动 |
| 设备选择和播报时机 | 模拟耳机失联、设备选错、语音延迟和切换对局。请用「试听提示音」确认实际出口 |
| 角色语音引擎 | 可选，需要 NVIDIA 显卡，另外下载 |
| 处理素材 | 在一台 RTX 4090 的 Windows 电脑和没有显卡的 Linux 上跑通。可选，另外下载 |

接下来打算做：收集真实对局反馈，把提示说得更清楚，增加可练的习惯。目前不支持云顶之弈和其他游戏。想法和问题都可以写在 [Issues](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/issues)，中英文都行。

## 许可

代码、标志和图片使用 [MIT](LICENSE) 许可。旧版本的插画见 [ARTWORK.md](ARTWORK.md)。可选的语音引擎和「处理素材」的模型从作者那里下载，[各有自己的许可](docs/manual.md#8-用自己的角色声音)。

本项目没有得到 Riot Games 的认可，也不代表 Riot Games 或任何参与制作、管理 Riot Games 作品的人的观点。Riot Games 及相关作品是 Riot Games, Inc. 的商标或注册商标。
