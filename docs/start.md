# 从零开始用 AI娘 · AI 游戏内实时教练和角色配音工作台

**第一次只用 01。** 有 Windows 10/11 64 位电脑和 Edge 或 Chrome 就能体验虚构对局、教练提示和复盘。中文录音还需要 Windows 中文语音。基础版不用显卡加速、Python、Git、API 密钥、游戏客户端或订阅。

## 一、下载、解压与启动

1. 打开 [Windows 新手包](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest/download/AI-Game-Coach-Windows.zip)。也可以在[发布页](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/releases/latest)的 Assets 里找 AI-Game-Coach-Windows.zip。Source code 是开发者用的源码。
2. 按 Win + E 打开文件资源管理器，点「下载」。右键这个 ZIP，选择「全部解压」。建议选择本机可写的短路径，例如 D 盘的 Coach 文件夹，没有 D 盘就选「文档」。别在压缩包预览里直接运行。
3. 打开解压出来的 AI-Game-Coach 文件夹，确认里面同时有 01、02、03、04 和 AI-Game-Coach.exe。若只下载了单个 EXE，也可双击体验基础版。进阶步骤请下载 ZIP。
4. 双击 **01-打开工作台.cmd**，保留黑色窗口。浏览器应自动打开。若没有，在地址栏输入 http://127.0.0.1:9897/ 并回车。页面右上角有「新手指南」，会显示已发现的中文语音、角色参考音和模型设置。
5. 程序尚未做数字签名。若来源不明、校验不符或系统报威胁，请停止运行，不要关闭防护。核对方法为在开始菜单打开 PowerShell，输入 Get-FileHash 加一个空格，把下载的 ZIP 拖进窗口，回车。比较 Hash 与同版 SHA256SUMS.txt 中 ZIP 对应的 64 位值，忽略大小写。

## 二、亲手做出第一条语音

1. 打开「实时教练」，点「暂停演示」，再点两次「下一幕」。教练会随着局面变化给出建议。点「送到配音台」。
2. 在「角色与参考音」选名字后带 zh-CN 的 Windows 声音。选录音位置 A，点「合成并试听」。看到「方案 A 已完成」就成功了。没自动播放可点录音条左侧三角。
3. 录音位置改成 B，换一种声音，或将语速调到 0.90 倍，再合成。分别点播放键比较，喜欢哪条就点那条的「下载 WAV」。浏览器一般把文件放进「下载」文件夹。刷新、关闭页面前先下载，A 和 B 没有自动存盘。
4. 打开「赛后复盘」→「填入示例」。修改击杀 / 阵亡 / 助攻，例如 4/3/8，点「生成复盘」。点「保存复盘」会下载 JSON 文件。下次点「导入记录」选回这个文件即可。复盘口播也能送到配音台。
5. 结束时关页面，再关黑色窗口。下次双击 01。基础版可离线使用。

**没有中文声音时**，按 Win + I，点「时间和语言」→「语音」→「管理语音」→「添加语音」，选择中文（简体，中国），等下载结束。部分版本可在「语言和区域」中打开中文的「语言选项」并安装「文本到语音」。重启工作台，再看右上角「新手指南」。详见[微软语音包说明](https://support.microsoft.com/zh-cn/accessibility/windows/narrator/appendix-a-supported-languages-and-voices)。如果电脑只有英文语音，选「系统离线语音」输入 Your team is ready. 也能试导出。浏览器本机语音只供试听，不能下载。

## 三、可选，用自己的录音做角色配音

这一步才需要 **IndexTTS 2.5**。封面角色是插画，包里不附赠角色录音。请只用自己的声音或明确获准的声音，尊重模型和声音授权。

**先检查电脑**

- 按 Ctrl + Shift + Esc 打开任务管理器，点「性能」，选 NVIDIA 的 GPU，看「专用 GPU 内存」总量。官方[模型页](https://huggingface.co/IndexTeam/IndexTTS-2.5)列出 Python 3.10–3.11、NVIDIA GPU 和约 6 GB 推理显存。实际用量受驱动、精度、句长和其他程序影响。请先关大型游戏，建议留出更多显存。只有集显、AMD 显卡或显存不够时请先用 01 和 Windows 声音。
- 保持联网。建议安装盘至少预留 40 GB 给依赖、模型、缓存和解压临时文件，实际占用会变化。尽量使用短路径，装好后不要移动整个目录。驱动过旧可从 [NVIDIA](https://www.nvidia.com/Download/index.aspx) 更新并重启。
- 阅读 [IndexTTS 项目](https://github.com/index-tts/index-tts)及[模型许可](https://huggingface.co/IndexTeam/IndexTTS-2.5/blob/main/LICENSE)。下载会访问 PyPI、GitHub、PyTorch 和 Hugging Face 等站点。先确认网络允许访问，下载用时取决于带宽。02 会运行外部开源组件。

**准备一份录音**

1. 在安静处录一人连续讲话的干声，建议先用 5–10 秒，不加音乐、回声或混响。如果已有授权 WAV 可直接跳到下一步。没有录音工具可安装 [Audacity](https://www.audacityteam.org/download/windows/)，选麦克风，点红色录制键，说完点停止，在「文件 → 导出音频」选择保存到电脑，格式选 WAV、单声道、16-bit PCM。
2. 文件资源管理器里打开「查看 → 显示 → 文件扩展名」。Windows 10 可在「查看」中勾选「文件扩展名」。把 WAV 复制到解压目录下的 voices → actor，改名为 **A.wav**。确认没有写成 A.wav.wav。MP3 和 M4A 需先导出为 WAV，单改后缀无效。
3. 可以先用 01 打开工作台，点右上角「本机模式」刷新，再看「角色配音」的下拉框。出现 actor · 参考 A 就表示文件位置对了。此时还不能用这个声音合成，接下来要启动引擎。

**安装和启动**

1. 首次双击 **02-安装角色引擎.cmd**。确认安装位置、显卡及许可后，输入英文字母 Y 再回车。回车不输 Y 会取消。等待 1/4 到 4/4 结束并显示「安装完成」。无需自己安装 Git 或 Python。
2. 安装助手验证 uv 和官方源码压缩包，创建本地 Python 3.11 环境，按上游锁文件装 PyTorch CUDA 12.8 版及其他依赖，下载 IndexTTS 2.5 权重，再准备语义、声纹和声码器等辅助模型。它们保存在 runtime 中，部分第三方组件还可能生成用户缓存。首次准备需要联网。这里使用独立的本机接口，无需另装官方网页界面、DeepSpeed 或 Flash Attention。
3. 双击 **03-启动角色引擎.cmd**。首次加载可能较慢。等出现「IndexTTS 2.5 已就绪」，保留窗口。只看到下载结束或模型日志还没到这一步。
4. 打开 01，若工作台已开就点右上角的连接状态刷新。确认显示「语音在线」，选 actor · 参考 A，先试「早上好，准备出发。」。听到结果并能下载 WAV 才算完成。下一次只需先开 03 再开 01。
5. 想做不同角色，在 voices 中新建另一个英文小写文件夹，各自放 A.wav，也可加 B.wav、C.wav。角色名限小写英文字母、数字、下划线或短横线，最多 32 个字符。这个 A/B/C 是音色参考，页面的录音位置 A/B 存放两次合成结果。
6. 想控制情绪，把同一角色的授权情绪录音放到 emo_clips → actor，比如 gentle.wav、urgent.wav。其他可用名称为 calm、sweet、playful、happy、excited、proud、tease、angry、sad。缺少对应文件时可能使用相近语气或参考原声。只有 Windows 声音时情绪控件灰色属正常。

## 四、可选，让本机大模型写教练建议

这一项与 02、03 独立。即使没有角色音源也能用。

1. 先关掉 01 的窗口。安装 [Ollama Windows 版](https://ollama.com/download/windows)，从开始菜单打开 Ollama。[系统要求](https://docs.ollama.com/windows)为 Windows 10 22H2 或更新版本。留出模型和软件所需空间。
2. 双击 **04-本地AI工作台.cmd**。首次会询问是否下载 [qwen2.5:3b](https://ollama.com/library/qwen2.5:3b)，约 1.9 GB。阅读模型说明后按 Y，等待完成。模型由 Ollama 独立管理。
3. 在「赛后复盘」点「本地 AI 复盘」，或在模拟对局点「询问本地 AI」。首次推理可能慢，检查是否返回具体笔记或建议。超时或模型返回格式异常时可重试，普通「生成复盘」仍可用。04 和 01 用同一端口，每次选一个。想同时使用角色配音时可以先开 03。

## 五、真实游戏和常见问题

- **为什么打开游戏仍显示模拟对局？** 公开版不会自行读取游戏。接真实局面需要另有获准使用的数据源，或已有兼容的本机教练 v3。两项均未打包。可手填赛后数据。开发者见[接入说明](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/blob/main/docs/connect.md)。
- **黑窗提示 9897 被占用**　先访问 http://127.0.0.1:9897/ 。如果已开了本工作台，关闭旧的工作台控制台再启动。不要结束不认识的程序。重启后旧页面需刷新。
- **找不到 exe**　回到 ZIP，重新全部解压，检查 01 与 EXE 是否在同一层。中文系统语音不可用时检查 Windows PowerShell 是否被组织策略限制。
- **02 卡住或报错**　记录停在第几步。检查安装盘空间和网络。超时或中断后关闭 03 再重跑 02，已有缓存可复用。若报路径过长，先备份 voices 与 emo_clips，再解压一个新副本到短路径重新安装。遇到缺失 VCRUNTIME 或 MSVCP DLL，请安装[微软 x64 运行库](https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist)并重启。CUDA 不可用时先排查 NVIDIA 驱动，参照上游 [安装说明](https://github.com/index-tts/index-tts)。
- **03 提示 9886 被占用**　检查是否已开了同一语音服务，不重复启动。若显示显存不足，关掉游戏和其他大模型，再启动 03，先用短句测试。
- **能看到角色但不能合成**　确认 03 窗口显示已就绪、录音是有效的 PCM WAV，并放在同一份解压目录。点右上角状态刷新。换短句重试。停止试听不会立即中断显卡上的推理。
- **04 找不到 Ollama**　先从开始菜单启动 Ollama，关闭再重开 04。仍找不到时注销并重新登录 Windows。网络或设备资源不足时先关 04，改开 01。
- **保存、卸载和反馈**　下载录音和复盘，备份自有声库后关闭各窗口。删除解压文件夹可移除主程序和其 runtime。浏览器站点数据、第三方缓存和 Ollama 需另行管理。[反馈问题](https://github.com/SeitenUsyou/AI-Realtime-Game-Coach-and-Voice-Studio/issues)时说明 Windows 版本、显卡、操作步骤、报错和软件版本，遮住姓名、路径、密钥、对局记录和声音素材。
