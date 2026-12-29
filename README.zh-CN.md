<p align="right"><a href="README.md">English</a> · <b>中文</b></p>

<p align="center"><img src="web/mark.svg" width="88" alt="标志：戴耳机的橙色小猫"></p>

<h1 align="center">AI 娘 · 英雄联盟实时教练与角色配音工作台</h1>

<p align="center"><b>耳机里听一句提醒，副屏上看原因，下一局只练一件事。</b><br>
Windows 海斗副屏教练 · 中文实战界面 · 中英双语模拟和配音工作台</p>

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

## 为什么做这位教练

我有将近十年没认真玩过 MOBA。回来第一局，操作还没找回来，已经被队友骂了。我想要的是一位能耐心陪我打的人。三张强化摆在面前，先帮我读清选项。等我有空看副屏，再告诉我为什么。

海斗是给海克斯大乱斗做的中文副屏教练。公开版 0.6.1 基于教练 3.8.2 r12.2。**不登录也能用本机读牌和英雄手册。** 想听角色说话，可以自己连接有权使用的声音和服务。

![海斗副屏上三张候选牌和逐张确认入口的模拟测试](docs/hex.png)

*这张图来自公开版浏览器测试，牌面和对局数据是模拟的。网页试玩演示的是双语工作台。*

## 第一局怎么用

1. 在 Windows 10 或 11 x64 上全部解压下载包。双击 **01-启动海斗.cmd**，在浏览器里打开副屏。先看顶部截图提示和「设置 → 截图与显示」。
2. 进入海克斯大乱斗。等三张牌完整显示，按 **F7**。先核对牌名。在游戏里选完后，再点副屏上的对应牌名记入复盘。点第二次可以撤销。教练不会替你操作游戏。
3. 想用 AI 时，再去「设置 → 账号登录」连接自己的客户端，开启 AI 回答。按 **F6** 问教练。先看短提示，再看解释。**F8** 切换语音，设备和音量可以单独调整。
4. 要先体验模拟对局、录音或双语配音工作台，打开 **05-打开工作台.cmd**。新旧入口可以分开使用。

## 看到阵容后，先看哪一招

你玩吸血鬼，队友是石头人。等他六级后撞起敌人，从侧面跟进，把血池留给反手。撞空就先退。碰到对面拉克丝，别指望躲在一个小兵后面就能避开她的光之束缚。

在「实战 → 阵容与难点」查看接招、退路和敌方连招。选择「标记难点」，点一个技能，下局遇到会优先显示。公开版按场上可见信息和内置技能资料提示，不查询其他玩家的历史战绩。它无法确认敌方技能是否可用。

已绑定 Codex 对话时，在「设置 → 回答与连接」分别选择局内和局外 GPT 模型、推理强度。选项取决于当前登录的客户端。新一轮消息生效，无需解绑。开局的对话同步保持静默，阵容简报可在「语音输出」关闭。

## 一个角色，一组对话

在「设置 → 回答与连接」先选「绑定局内对话」，为当前角色保存一条空闲对话。再点「连接局外对话」，顶部可以跟随局内角色，或单独选另一位。每个角色有自己的局内和局外目标。切回来会显示之前的 ID，切换本身不会派发设定。新角色没有绑定时显示空白，已有冲突会提示换 ID 或解除多余的本机绑定。

等级只提醒一句，例如“小鱼人六级了，防大招”。关闭「敌方技能与个人难点」后，等级、装备、复活提醒一起静音，副屏仍能查看阵容建议。

## 截图和费用

| 操作 | 会发生什么 |
| --- | --- |
| 首次启动 | AI 回答、自动提问和本机留图默认关闭。F7 会截取游戏画面在本机识别。 |
| 开启 AI 后 | **图片发送默认是游戏窗口原分辨率**。手动提问和允许带图的自动请求可能把昵称、聊天等交给所选服务。可改为仅强化牌区域或完全不发图。 |
| 绑定对话 | 请为局内和局外各准备一条空闲对话。设定只在确认后发送。启用局外事件分析后，相关文字和局内回复会进入局外历史。 |
| 云端语音 | 密钥默认在 Windows 凭据管理器中保存。启用付费合成时可记住本角色的播报授权，重启后沿用，换角色失效。可用本机字幕代替。私人角色设定、声线、模型和服务额度不随包发布。 |

本机运行的程序会按所选功能访问外部服务。连接前请看[数据边界](SECURITY.md)和[海斗使用说明](docs/manual.md)。首次使用建议先在非实战环境熟悉按键。程序未签名，可用发布页的 `SHA256SUMS.txt` 核对文件。

## 给开发者

```powershell
python -m pip install -r requirements-hex.txt
python run.py --hex
```

海斗开发建议使用 Windows x64 和 Python 3.11 或 3.13。双语工作台可单独运行 `python run.py --studio`。参见[开发接入](docs/connect.md)、[版本记录](CHANGELOG.md)和[贡献说明](CONTRIBUTING.md)。本版聚焦海克斯大乱斗，未发布排位陪练。

## 使用范围

代码采用 [MIT 许可](LICENSE)。游戏数据、商标、外部模型和音频各自适用原权利人的条款。实战使用和分发前请核对 [Riot 开发者政策](https://developer.riotgames.com/docs/lol)。本项目未宣称通过官方审核。

本项目没有得到 Riot Games 的认可，也不代表 Riot Games 或任何参与制作、管理 Riot Games 作品的人的观点。Riot Games 及相关作品是 Riot Games, Inc. 的商标或注册商标。
