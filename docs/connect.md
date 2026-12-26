# 本机接入指南

第一次用 Windows 版，请先看[从零开始](start.md)。这里记录源码启动方式与接口约定。

## 1. 实时局面

在同一目录的两个终端依次执行下面两条命令。写入器会产生两分钟虚构数据，并且拒绝覆盖已有文件。

```sh
python examples/replay.py
python run.py --feed frame.json
```

你也可以让自己的程序定期原子替换这个 UTF-8 JSON 文件。每次写一个完整对象，最长 8192 字节。工作台每秒读取一次，超过 10 秒未更新会停止沿用旧数据。

```json
{"clock":"08:21","level":9,"hp":72,"allies":2,"enemies":3,"combat":true,"unspent":false}
```

- `clock` 为对局时间，格式 mm:ss。`level` 是本人等级。`hp` 为整数生命百分比。
- `allies` 不含自己，`enemies` 只填附近已知且可见的对手人数。两项根据你的游戏和场景确定同一范围。
- `combat` 表示交战中，`unspent` 表示存在未用的技能点，均为布尔值。
- 只使用游戏明确允许的数据。应用不扫描游戏进程、记录按键或自动操作游戏。面向具体游戏发布产品前请核对游戏方的注册和数据政策，例如 [Riot 的开发要求](https://developer.riotgames.com/docs/lol)。

## 2. 本机 AI

启动已有的 Ollama 服务，运行 `ollama list` 查看已安装的本地模型，再执行 `python run.py --model 模型名`。选择能以 JSON 输出中文的模型。

「询问本地 AI」只发送当前局面字段，「本地 AI 复盘」只发送当前表单中的对局数据。工作台调用本机 11434 的 `POST /api/chat`，不下载模型。游戏数据变化明显或回答过期时会丢弃该条建议。默认规则无需模型，界面标示来源。

## 3. 角色音源

Windows x64 可用 02 安装和 03 启动随附的本机适配器。源码用户可依次执行 python run.py --install-voice 和 python run.py --start-voice，在另一个终端执行 python run.py。三个命令要在同一目录运行，指定 --assets 时也要保持一致。官方模型本身不提供本工具需要的 HTTP 接口。请使用自己的录音或明确授权的声音，不要把声库提交到 Git。

```text
my-assets/
  voices/
    actor/
      A.wav
      B.wav
  emo_clips/
    actor/
      happy.wav
      gentle.wav
      urgent.wav
```

执行 `python run.py --assets "my-assets"`。角色目录名支持小写字母、数字、短横线和下划线，长度 1–32。每个角色支持 A、B、C 三个参考音位置。每种情绪可以另放同名加数字后缀的片段，如 `happy_2.wav`。

语音服务须在同一台电脑上。工作台先请求 `GET http://127.0.0.1:9886/health`，检查 `ok`、`loaded`、`ckpt_exists` 均为 true。再向 `POST /tts` 发送 JSON，接收完整的 PCM WAV。

```json
{"text":"今天辛苦了。","lang":"ZH","spk_audio_prompt":"/local/voices/actor/A.wav","mood":"gentle","emo_alpha":0.72,"duration_factor":1.04,"emo_audio_prompt":"/local/emo_clips/actor/gentle.wav","seed":2026}
```

参考音路径由服务端按本机目录解析。可选字段为情绪片段和随机种子。停止试听会中断页面请求，已开始的服务端计算可能继续。只在可信的本机语音服务上使用。浏览器试听仅选择标为本机的语音。系统合成使用 Windows PowerShell 调用 WinRT 或 System.Speech，无须访问角色服务。

## 4. 已有副屏教练

先启动本机教练 v3，再用 `python run.py --bridge --assets "声库根目录"`。只有显式传入 `--bridge` 时才会访问本机 9884。连接器要求 `GET /api/health` 标识正确，从 `/api/state` 选取播报、局面字段和赛后统计，不将完整状态返回工作台页面。可从实时页打开原副屏。

只在局外确认同步后才会向 `POST /api/cfg` 写入角色、参考音、语速和情绪强度，随后重新读取进行核对。对局期间由原副屏主持播报，暂停工作台录制。新用户用演示或实时 JSON 即可，无须安装此私有客户端。

## 5. 排查

- 页面打不开时，在终端查看端口占用信息。可追加 `--port 9900` 改端口。
- 出现上次会话失效的提示时刷新页面。请先下载要保留的录音。
- 新增声音后点击右上角连接状态刷新列表。系统没有中文语音包时，可输入 `Your team is ready.` 先验证 WAV 导出。
- 退出时在控制台按 Ctrl+C。只关闭页面不会结束本机服务。
