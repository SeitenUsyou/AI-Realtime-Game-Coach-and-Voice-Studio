# 开发者接入

[English](connect.en.md) · [完整说明书](manual.md) · [返回首页](../README.zh-CN.md)

## 海斗 · 01

Windows x64 建议使用 Python 3.11 或 3.13。在虚拟环境中安装依赖，运行离线自检。实际启动命令放在最后一行。

```powershell
python -m pip install -r requirements-hex.txt
python -I -B -X utf8 tools/check_hex.py
python run.py --hex
```

`hex/lol_coach_pro_v3.py` 负责服务和排队，`hex/coach_v3/ui.html` 是浏览器界面。识别由 `card_reader.py` 处理，`match_chat.py` 和 `conversation_link.py` 管理对话，`hex/voice_v2` 处理设备、授权和播放。源码版可选用 `python tools/build_dictation.py` 构建 Windows 听写助手。发布包会单独编译它。实战截屏和费用见[使用说明](manual.md)。

## 双语工作台 · 05

主程序只用 Python 3.10+ 标准库。页面是普通的 HTML、CSS 和 JavaScript，不需要构建。

```sh
python run.py --studio                             # 打开工作台
python -B -m unittest discover -s tests -v         # 全部测试，不需要游戏或显卡
node --check web/app.js && node --check web/words.js && node --check web/prep.js
```

## 不开游戏也能开发

```sh
python run.py --simulate 2998                      # 终端 1：一个假的 Live Client Data 接口
python run.py --lol-url http://127.0.0.1:2998      # 终端 2：工作台，选「我的 LOL 对局」
```

**任何**读取这个接口的 LOL 工具都能用它来测试。它把一场 25 分钟的对局压缩成两分钟，包含阵亡、连杀、争夺目标和 `GameEnd` 事件：

| 路径 | 内容 |
| --- | --- |
| `/liveclientdata/allgamedata` | 全部数据 |
| `/liveclientdata/activeplayer` | 本机玩家 |
| `/liveclientdata/playerlist` | 十名玩家 |
| `/liveclientdata/eventdata` | 目前为止的事件 |
| `/liveclientdata/gamestats` | 模式、地图和时间 |

它在本机用普通 HTTP，真实游戏用 HTTPS 和 Riot 自己的证书。装备、符文和召唤师技能的细节留空。想换一场对局，改 `studio/sim.py` 里的 `SCENES`。

## 实时教练的结构

| 文件 | 负责什么 |
| --- | --- |
| `studio/lol.py` | 读取接口，核对 Riot 根证书，**去掉所有玩家名字** |
| `studio/tracker.py` | 跟踪一局，决定说哪一句，统计复盘要用的数字 |
| `studio/cues.py` | 所有中英文提示，以及优先级和间隔 |
| `studio/session.py` | 后台读取、演示、对局结束 |
| `studio/shop.py` | 按玩家选好的装备和手上的金币算这一趟买什么，下载价格表 |
| `studio/notes.py` | 详细笔记，以及让本地模型在另一个线程里补充 |
| `studio/review.py` | 复盘、挑选目标、对比进步 |
| `studio/live.py` | 自定义 JSON 数据和本地模型 |
| `studio/voice.py`、`moods.py`、`speech_text.py` | 声音、语气和中文读音 |
| `studio/prep.py`、`setup_prep.py` | 「处理素材」：安装、一次处理一个文件、保存成角色 |
| `studio/prep_worker.py`、`prep_net.py` | 在另一个 Python 里运行：读文件、去音乐、去回声、切段 |
| `web/words.js` | 中英文界面文字 |

**新增一条提示**分三步：在 `CUES` 写句子，在 `tracker.py` 写条件，在 `tools/build_docs.py` 写说明并运行它。测试会检查每条提示都给了选择，并且中英文齐全。

**写提示的规则**：只用玩家本来就能看到的信息。给选择，不下命令。不推算敌方冷却，不显示胜率，不给玩家打分。见 [Riot 的规则](https://developer.riotgames.com/docs/lol)。

## 自定义数据

给其他游戏或你自己的工具用。至少每 10 秒替换一次 UTF-8 JSON 文件，最长 8192 字节，再用 `--feed` 启动。

```sh
python examples/replay.py                          # 写两分钟虚构数据
python run.py --feed frame.json
```

```json
{"clock":"08:21","level":9,"hp":72,"allies":2,"enemies":3,"combat":true,"unspent":false}
```

- `clock` 是对局时间，格式 mm:ss。`hp` 是整数百分比。
- `allies` 是附近的队友数，不含自己。`enemies` 是附近能看到的对手数。
- `combat` 表示正在交战，`unspent` 表示有技能点没加。
- 先写到临时文件再改名，读取方就不会读到半份数据。

## 语音服务

工作台调用本机 9886 端口。自带的 IndexTTS 2.5 适配器实现了这个接口，也可以自己写一个。

`GET /health` 返回 `ok`、`loaded`、`ckpt_exists`，都为 true。`POST /tts` 接收 JSON，返回一段 PCM WAV：

```json
{"text":"今天辛苦了。","lang":"ZH","spk_audio_prompt":"/local/voices/actor/A.wav","mood":"gentle","emo_alpha":0.72,"duration_factor":1.04,"emo_audio_prompt":"/local/emo_clips/actor/gentle.wav","seed":2026}
```

`lang` 是 `ZH` 或 `EN`。`emo_audio_prompt` 和 `seed` 可省略。路径由工作台在本机解析，不接受浏览器传入的路径。

## 安全设计

- 只监听 127.0.0.1。请求要有正确的 `Host`、`Origin`，以及每次启动都会更换的令牌。
- `--lol-url` 只接受本机地址。
- 用 Riot 公布的根证书核对游戏证书。认不出时会继续读取，并在页面上说明。请求里没有任何秘密。
- 可选语音引擎的下载固定了版本，安装工具和源码包会核对 SHA-256。

## 已有的副屏教练

`--bridge` 用来连接 9884 端口上一个单独的私有副屏教练。它不属于本项目，新用户不需要。
