![五位 AI 娘角色横幅](docs/cover.jpg)

# AI娘 · AI 游戏内实时教练和角色配音工作台

## 打 LOL 时，让 AI娘 手把手实时教你

**目前主要面向《英雄联盟》（LOL）。接入实时局面并开启播报后，你一边打，AI娘 一边用你选的声音提醒你。** 打团来不及读字时，先听一句最要紧的。想弄明白为什么，再看屏幕上的解释。

[**下载 Windows 新手包**](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach-Windows.zip)　·　[一步一步看图操作](docs/start.md)　·　[发布与校验](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest)　·　[English](README.en.md)　·　[反馈问题](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/issues)

| 这一刻你在想 | 耳机里会听到什么 | 看完提示就能试的动作 |
| --- | --- | --- |
| 这波该不该接？ | 「附近是 2 打 3，留意退路。」 | 看看队友离你多远，先拉开，等支援到位 |
| 残血了还要不要追？ | 「剩余生命 23%，小心下一轮伤害。」 | 先找安全位置，把位移留给撤退 |
| 团战站哪儿？ | 「留意前排的位置，跟队友保持能互相支援的距离。」 | 看一眼前排和自己的距离，再往前走 |

**现在就能听。** 打开 01，点「开启播报」，在模拟对局里听 AI娘 随局面变化给提示。打完再把战绩填进去，让教练挑一件下局值得练的事。喜欢哪种声音，去配音台录两版再选。

**接入实战前请注意**　公开版默认播放模拟对局，不会自动读取 LOL。真实对局需要另接游戏允许的数据源或已有的副屏教练 v3。基础播报用 Windows 声音，封面角色没有附带音源。

**基础功能在自己电脑上运行，无需注册、密钥或模型下载。** 看[带截图的新手教程](docs/start.md)，从解压到听见第一句提醒，一步一步跟着做。

## 从这里开始

Windows x64 用户下载上方 ZIP，右键「全部解压」，打开解压后的文件夹。双击 **00-第一次用请看这里.html** 看离线图文教程，或者双击 **01-打开工作台.cmd**。保留打开的窗口，浏览器会进入[本机工作台](http://127.0.0.1:9897/)。右上角「新手指南」可以检查声音和角色服务。只试基础功能也可单独下载 [EXE](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach.exe)。程序未签名，发布页提供 SHA-256。

| 想做什么 | 怎么开始 | 额外准备 |
| --- | --- | --- |
| 看教练如何判断局面 | 01 → 暂停演示 → 下一幕 | 自带 6 幕模拟对局 |
| 导出第一条中文 WAV | 送到配音台 → 合成并试听 → 下载 WAV | Windows 中文语音包，缺少时看[第 2 节](docs/start.md) |
| 给自己刚打完的一局写复盘 | 赛后复盘 → 填数字或导入报告 → 生成复盘 | 无需接游戏或大模型 |
| 用自己的声音做角色 | 02 安装一次，再开 03 和 01 | NVIDIA 显卡、联网下载模型、授权 WAV，见[第 3 节](docs/start.md) |
| 让本地 AI 回答问题 | 安装 Ollama 后用 04 启动 | 单独下载本地模型，见[第 4 节](docs/start.md) |
| 接入实战数据 | [实时数据接口](docs/connect.md)或已有副屏教练 v3 | 本项目不提供私有客户端，不自动读取游戏 |

## 01　实时教练 · 忙的时候，先听最重要的一句

![模拟对局中的实时建议、局面与播报声音](docs/live.jpg)

- **看见建议的依据。** 对局时钟、等级、剩余生命、附近友方和可见对手同屏显示。生命过低、局部人数劣势、交战、阵亡、升级和空档都有对应建议与解释。
- **减少重复打扰。** 播报可单独开关，连续相同的提示会合并。播报模块按优先级、主题和间隔筛选，交战时优先短句。刚错过一条，最近四条教练记录可单独送去配音。
- **零准备体验节奏。** 内置演示每 8 秒切换一幕，支持暂停、继续、手动切换。在教练页换播报声音，配音台也会同步选择。
- **接入自己的数据。** 每秒检查本机 JSON，超过 10 秒未更新会停止沿用旧数据。可选本地模型回答当前局面问题，数据发生显著变化时丢弃过期回答。
- **已有副屏的用户**可查看兼容客户端提供的建议、跳转原副屏和读取上局。实战期间让原客户端负责播报，局外经确认可同步角色、参考音、语速与情绪强度，并回读检查。

## 02　赛后复盘 · 把一整局变成一个能练的动作

![从示例对局生成观察、回看重点、下局练习和角色口播](docs/review.jpg)

- **少填也能用。** 输入角色、胜负、击杀 / 阵亡 / 助攻和参团率。带 3000 金阵亡次数、存活不超过 25 秒的次数可选填。也能导入[单局 JSON](examples/match.json) 或兼容教练 v3 的 Markdown 报告。
- **读完知道下一局要做什么。** 一份笔记包含本局观察、值得回看、下局练习和角色口播。修改数据后重新生成，防止保存过时的结论。
- **方便回看和分享。** 导出含数据和笔记的 JSON，可再次导入数据。口播能直接带入配音台，文字可继续修改。可选 Ollama 本机复盘或读取已连接副屏的赛后结论。

## 03　角色配音 · 同一句台词，听完再选

![两个 Windows 中文声音的 A/B 录音与 WAV 下载](docs/voice.jpg)

| 功能 | 带来的便利 |
| --- | --- |
| 独立台词编辑 | 可直接输入最多 600 字，也可从提示或复盘带入。覆盖正在编辑的台词前会询问 |
| 本机声音 | 自动发现 Windows 中文语音，可试听和导出 WAV。浏览器本机语音可快速试听 |
| A/B 两条录音 | 分开合成、播放、载入参数和下载。重新录一条时另一条保留。刷新前请先下载 |
| 读音预览 | 合成前检查比分、百分数、KDA 和部分多音字的朗读处理，保留原稿 |
| 语速和风格 | 0.80–1.25 倍语速。接角色引擎后可调 20%–100% 情绪强度、指定随机种子或保留原声 |
| 多角色和参考音 | 每个角色可放 A、B、C 三种参考音，另配情绪片段。可在同一台电脑维护多组自有声库 |
| 情绪匹配 | 支持平静、温柔、甜美、俏皮、高兴、激动、自信、调侃、焦急、生气、伤心。可用中英文标签或自动判断。参考音不足时回退到相近语气或原声，录音条标出结果 |
| 导出与试听控制 | 活动录音可停止试听，切换页面会停止播放。已开始的引擎推理可能继续完成 |

## 运行与开发

源代码需要 Python 3.10 或更高版本，主程序只用标准库。下载并解压[源码 ZIP](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/archive/refs/heads/main.zip)，在项目文件夹执行 `python run.py`，Windows 也可双击 `start.cmd`。

| 命令 | 作用 |
| --- | --- |
| `python run.py --feed frame.json` | 使用自己的事件源，另附[示例写入器](examples/replay.py) |
| `python run.py --model 模型名` | 启用本机 Ollama 问答和复盘 |
| `python run.py --install-voice` / `--start-voice` | 在 Windows x64 安装或启动可选的 IndexTTS 2.5 环境 |
| `python run.py --assets 声库根目录` | 扫描当前声库 |
| `python run.py --bridge` | 显式连接已有的副屏教练 v3 |
| `python -B -m unittest discover -s tests -v` | 运行自动化测试 |

工作台只监听本机地址。设置保存在浏览器，录音保存在当前页面内存。外部引擎可能独立记录日志或联网。仅使用获授权的声音和游戏数据，不要提交真人录音、密钥或个人记录。详见[接入指南](docs/connect.md)、[贡献说明](CONTRIBUTING.md)和[更新记录](CHANGELOG.md)。

## 署名与许可

[MIT](LICENSE) 适用于项目代码。横幅为 AI 辅助创作的非商业二创，角色设计来自 [ZipZipPipe](https://www.pixiv.net/artworks/148186519)，DeepSeek 鲸鱼娘原型来自上善无形。图片、外部模型和声音单独适用各自条款，详见[插画署名与使用范围](ARTWORK.md)。封面不代表内置对应角色音源。

This project is not endorsed by Riot Games and does not reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
