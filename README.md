![AI 游戏内实时教练和角色配音工作台](docs/cover.jpg)

# AI 游戏内实时教练和角色配音工作台

[Windows 便携版](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest) · [English](README.en.md) · [下载源码 ZIP](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/archive/refs/heads/main.zip) · [接入指南](docs/connect.md) · [反馈问题](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/issues) · [MIT](LICENSE)

**附近是 2 打 3，留意退路。** 把这句提醒送到配音台，试试焦急和冷静两种语气。下一次，选你听着更清楚的那种。

这个本机工作台把实时局面、赛后复盘和角色配音放在一起。可以接入自己的游戏事件源，也可以只打开配音页，录两版台词，比较后下载 WAV。

## 一分钟试用

**Windows 便携版**　从[发布页](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest)下载并运行 **AI-Game-Coach.exe**，无需安装 Python。程序未签名，发布页提供 SHA-256 校验值。

**源码运行**　下载并解压源码，安装 [Python 3.10 或更新版本](https://www.python.org/downloads/)。Windows 双击 **start.cmd**，或在项目目录运行以下命令。主程序仅依赖 Python 标准库。

```sh
python run.py
```

浏览器会打开 [本机工作台](http://127.0.0.1:9897/)。保留终端窗口，结束时按 Ctrl+C。

1. 在「实时教练」点两次「下一幕」，观察人数和提醒的变化。点击「送到配音台」。
2. 选择音源，录入方案 A。改变语速，切换到 B 并再次合成。两个版本可以反复试听和下载。
3. 在「赛后复盘」试试把示例里的短时阵亡改成 0，重新生成复盘，看看下局练习有何不同。

**默认打开的是虚构对局，本地规则可直接运行。** 真实对局需要你提供获准使用的实时数据，或者已有的副屏教练 v3。仓库不包含原私有客户端、游戏数据包、用户录音或模型权重。生成式 AI、角色音色需要另外接入本机服务。

## 实时教练

![模拟局面和英雄联盟默认键位](docs/live.jpg)

工作台每秒读取一次局面，显示血量、等级和附近可见人数。重复提示会合并，战斗时优先播报短句。演示之外，可运行 [示例事件写入器](examples/replay.py)，或按[数据格式](docs/connect.md)连接自己的程序。

| 功能 | 默认按键 | 说明 |
| --- | --- | --- |
| 英雄技能 1 / 2 / 3 / 大招 | Q / W / E / R | 工作台支持自定义与恢复默认 |
| 两个召唤师技能槽 | D / F | 不预设哪个槽位是闪现 |
| 原副屏问战术 / 比强化 / 语音开关 | F6 / F7 / F8 | 仅由已有副屏客户端处理 |
| 配音台合成 / 停止 | Ctrl+Enter / Esc | 只在浏览器页面操作 |

键位转换仅影响工作台的显示与朗读，不改动游戏设置，不拦截游戏按键。原副屏自己播放的语音沿用它的设置。

## 角色配音

![本地服务接入后的两组配音](docs/voice.jpg)

- 支持中英文情绪标签，如 `[温柔]`、`[excited]`。角色服务支持 11 类情绪与原声，缺少对应片段时显示实际匹配。
- 只处理朗读副本中的按键、比分、KDA、百分数和部分中文多音字。支持 0.8–1.25 倍语速、情绪强度和随机种子。
- Windows 系统离线声音可导出 WAV，中文需要对应语言包。浏览器本地声音可试听。截图中的自定义音源需要兼容服务和自己有权使用的参考音。
- 录音保留在当前页面。导出后再刷新，避免丢失 A/B 录音。

## 赛后复盘

![示例复盘](docs/review.jpg)

填写数据或导入[单局 JSON](examples/match.json) 和副屏教练 v3 的 Markdown 报告。输出包含本局观察、回看问题、练习和可直接配音的短句。可选配本机 Ollama 模型，或读取已连接副屏的赛后 AI 结论。

## 接入与开发

| 入口 | 用途 |
| --- | --- |
| `python run.py --feed frame.json` | 每秒读取新的游戏快照 |
| `python run.py --model 模型名` | 启用本机 Ollama 提问和复盘 |
| `python run.py --assets 声库根目录` | 检测本机参考音和兼容语音服务 |
| `python run.py --bridge` | 连接已运行的副屏 v3，局外可按确认同步音色 |
| `python -B -m unittest discover -s tests -v` | 运行离线测试 |

以上参数可以组合使用。详细接口和限制见[接入指南](docs/connect.md)。欢迎提交可复现的问题与改进，详见 [CONTRIBUTING](CONTRIBUTING.md)。

服务只监听本机回环地址。工作台不收集遥测，浏览器会记住键位和音色参数。你选择连接的模型、语音或副屏服务有独立的日志与联网行为。切勿提交真实战绩、声音样本或账号信息。请遵守对应游戏的数据使用和公平性规定。

This project is not endorsed by Riot Games and does not reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games and all associated properties are trademarks or registered trademarks of Riot Games, Inc.

项目代码采用 [MIT](LICENSE) 许可证。封面使用为此项目生成的原创角色插图。外部游戏、模型和语音资产的许可由各自权利人决定。
