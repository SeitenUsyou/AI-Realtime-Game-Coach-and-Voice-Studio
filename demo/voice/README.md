# Sample coach voices · 示例教练声音

The web demo speaks with three voices. They are **synthetic**: the open model [Qwen3-TTS 1.7B VoiceDesign](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign) (Apache 2.0) created each one from a short text description. No recording of a person or an existing character was used as a reference.

| File name | Name in the page | Description given to the model (translated) |
| --- | --- | --- |
| `neko-…` | Proud kitten · 傲娇小猫 | A clear, high, energetic young voice, proud like a kitten but caring |
| `sweet-…` | Sweet teammate · 甜软队友 | A soft, sweet, playful young voice, like a friend playing along |
| `calm-…` | Calm coach · 沉稳教练 | A warm, composed middle voice, like a reliable esports commentator |

The lines were then recorded with [Qwen3-TTS 1.7B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) (Apache 2.0), which kept each designed voice the same from line to line. `lines.json` links a sentence to its clip. A sentence without a clip is read by the browser's own voice, so wording can change freely.

**The before and after sample.** `material-…-before.mp3` is the calm voice with music and an echo added on purpose: the music was written note by note in code for this project, the echo is computed. `material-…-after.mp3` is what "Prepare a voice" made of it, with nothing edited afterwards.

The clips may be used like the rest of the project under the [MIT license](../../LICENSE). They are not part of the Windows download, where you choose an installed voice or your own.

---

网页演示里的三个声音是**合成**的：用开源模型 Qwen3-TTS（Apache 2.0）按一段文字描述生成，没有拿任何真人或现有角色的录音当参考。`lines.json` 记录每句话对应哪个文件，找不到录音的句子会改用浏览器自带的声音。`material-…-before.mp3` 是故意加了音乐和回声的「沉稳教练」，音乐是为本项目用代码逐个音符写的，回声是算出来的。`material-…-after.mp3` 是「处理素材」直接得到的结果，之后没有再修。这些音频和项目其他内容一样，按 MIT 许可使用。Windows 下载包里不包含它们。
