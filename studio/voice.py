"""Reference discovery and short, in-memory WAV takes. Only local, named endpoints."""
import io
import json
from functools import lru_cache
import math
import os
from pathlib import Path
import re
import subprocess
import threading
import wave

from . import links, moods, speech_text

BUSY = threading.Lock()
KNOWN = ("gemini", "gpt", "claude", "grok", "deepseek", "qwen", "kimi")


def voices(root):
    """The browser can select an ID. It cannot supply an audio path."""
    assets = Path(root).resolve()
    result = {}
    for group in ("voices", "ai_voice_clean", "gemini_voice_clean"):
        base = assets / group
        if not base.is_dir():
            continue
        for p in sorted(base.glob("*.wav" if group == "gemini_voice_clean" else "*/*.wav")):
            name = "gemini" if group == "gemini_voice_clean" else p.parent.name
            if not re.fullmatch("[a-z0-9_-]{1,32}", name):
                continue
            preset = re.fullmatch(r"(?:[a-z_]+_ref_)?([ABC])(?:_raw_vocals)?", p.stem)
            if preset and p.is_file() and assets in p.resolve().parents:
                result[name+"/"+preset[1]] = p.resolve()
    return result


def scalar(raw, lo, hi):
    if type(raw) not in (float, int) or not math.isfinite(raw) or not lo <= raw <= hi:
        raise ValueError("语速或情绪强度超出范围")
    return round(raw, 3)


def options(data):
    return scalar(data.get("speed", 1), .8, 1.25), scalar(data.get("strength", .72), .2, 1)


def build(data, root):
    text = data.get("text")
    if not isinstance(text, str) or len(text) > 600:
        raise ValueError("台词长度应为 1–600 字")
    line, tag = moods.split_tag(text.strip())
    if not line.strip():
        raise ValueError("请输入具体的台词")
    voice = data.get("voice", "system")
    mood = data.get("mood", "auto")
    if mood not in (*moods.MOODS, "natural", "auto"):
        raise ValueError("无法识别情绪")
    target = moods.detect(line, tag) if mood == "auto" else mood
    speed, strength = options(data)
    if isinstance(voice, str) and voice in windows_voices():
        return dict(text=speech_text.prepare(line, phonetic=False), speed=speed,
                    index=int(voice[3:])), target, "system"
    if voice == "system":
        return {"text": speech_text.prepare(line, phonetic=False), "speed": speed}, target, "system"
    if not isinstance(voice, str) or voice not in (refs := voices(root)):
        raise ValueError("未找到这组参考音")
    req = dict(text=speech_text.prepare(line), lang="ZH" if re.search(r"[\u3400-\u9fff]", line) else "EN", mood=target, emo_alpha=strength,
               spk_audio_prompt=str(refs[voice]), duration_factor=max(.75, min(1.35, moods.SPEED.get(target, 1)/speed)))
    if data.get("seed") is not None:
        if type(data["seed"]) is not int or not 0 <= data["seed"] <= 2147483647:
            raise ValueError("随机种子无效")
        req["seed"] = data["seed"]
    actual = moods.tune(req, root, voice.split("/")[0])
    if "emo_audio_prompt" in req and Path(root).resolve() not in Path(req["emo_audio_prompt"]).resolve().parents:
        raise ValueError("情绪文件超出声库目录")
    return req, target, actual


# The script is fixed. User text travels only through stdin as UTF-8, never as a command.
SAPI = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$reader = New-Object IO.StreamReader([Console]::OpenStandardInput(),[Text.Encoding]::UTF8)
$cfg = $reader.ReadToEnd() | ConvertFrom-Json
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  if ($cfg.text -match '[\u3400-\u9fff]') {
    $zh = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'zh-*' } | Select-Object -First 1
    if (!$zh) { exit 13 }
    $s.SelectVoice($zh.VoiceInfo.Name)
  }
  $s.Rate = [int][Math]::Round(([double]$cfg.speed - 1) * 7)
  $audio = New-Object IO.MemoryStream
  $s.SetOutputToWaveStream($audio)
  $s.Speak([string]$cfg.text)
  $s.SetOutputToNull()
  $buffer = $audio.ToArray()
  [Console]::OpenStandardOutput().Write($buffer,0,$buffer.Length)
} finally { $s.Dispose() }
"""


WINRT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
[void][Windows.Storage.Streams.DataReader,Windows.Storage.Streams,ContentType=WindowsRuntime]
$cfg = [IO.StreamReader]::new([Console]::OpenStandardInput(),[Text.Encoding]::UTF8).ReadToEnd() | ConvertFrom-Json
$voices = @([Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.Language -like "zh-*" -or $_.Language -like "en-*" } | Sort-Object -Property @{Expression="Language";Descending=$true},Id)
if ($cfg.list) {
  ConvertTo-Json -Compress -InputObject @($voices | ForEach-Object { $_.DisplayName + " (" + $_.Language + ")" })
  exit 0
}
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Length -eq 1 -and
  $_.GetParameters().Length -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Wait-VoiceOperation($op, $kind) {
  $method.MakeGenericMethod($kind).Invoke($null,@($op)).GetAwaiter().GetResult()
}
$s = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::new()
try {
  $s.Voice = $voices[[int]$cfg.index]
  $s.Options.SpeakingRate = [double]$cfg.speed
  $stream = Wait-VoiceOperation ($s.SynthesizeTextToStreamAsync([string]$cfg.text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime])
  $r = [Windows.Storage.Streams.DataReader]::new($stream.GetInputStreamAt(0))
  $count = Wait-VoiceOperation ($r.LoadAsync([uint32]$stream.Size)) ([uint32])
  $bytes = New-Object byte[] $count
  $r.ReadBytes($bytes)
  [Console]::OpenStandardOutput().Write($bytes,0,$bytes.Length)
} finally { $s.Dispose() }
"""


def powershell(script, req):
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", script],
                          input=json.dumps(req, ensure_ascii=False).encode(), capture_output=True,
                          timeout=15 if req.get("list") else 45, creationflags=subprocess.CREATE_NO_WINDOW)


@lru_cache(maxsize=1)
def windows_voices():
    if os.name == "nt":
        try:
            names = json.loads(powershell(WINRT, {"list": True}).stdout)
            if isinstance(names, list):
                return {f"win{i}": name for i, name in enumerate(names) if isinstance(name, str)}
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    return {}


def windows_wave(req):
    if os.name != "nt":
        raise ValueError("系统 WAV 仅在 Windows 可用。请使用浏览器试听或连接本地语音引擎")
    result = powershell(WINRT if "index" in req else SAPI, req)
    if result.returncode == 13:
        raise ValueError("请点「新手指南」查看中文语音包安装步骤，也可先输入英文测试")
    if result.returncode:
        raise ValueError("未能调用 Windows 离线语音，请检查语音包")
    return result.stdout


def render(data, root, bridge=False):
    req, target, actual = build(data, root)
    if not BUSY.acquire(False):
        raise ValueError("上一段仍在合成，请稍候")
    try:
        if bridge and links.online(9884):
            state = links.lobby()
            if state.get("voice", {}).get("speaking"):
                raise ValueError("请等待教练播报结束")
        if actual == "system":
            raw = windows_wave(req)
        else:
            if not links.online(9886):
                raise ValueError("请先启动本机 IndexTTS 兼容服务（9886）")
            raw = links.local(9886, "/tts", req, binary=True, timeout=125)
        with wave.open(io.BytesIO(raw), "rb") as audio:
            if audio.getnframes() < 2 or audio.getframerate() <= 0:
                raise ValueError("语音引擎返回了空录音")
        return raw, target, actual
    finally:
        BUSY.release()
