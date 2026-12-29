"""海克斯选牌，一排三张或四张。只处理调用方传入的裁图，不读取桌面或持久化图像。"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import subprocess
import time
import threading
import unicodedata
from pathlib import Path

from PIL import Image, ImageOps

# Windows PowerShell 5.1 的 WinRT 投影可直接调用 OCR。脚本固定，图像只走标准输入。
_PS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.DataWriter,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Length -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
function Wait-Operation($op,[Type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
    return $task.GetAwaiter().GetResult()
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new("zh-Hans-CN"))
if ($null -eq $engine) { exit 2 }
$buffer = [System.IO.MemoryStream]::new()
[Console]::OpenStandardInput().CopyTo($buffer)
$stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
$writer = [Windows.Storage.Streams.DataWriter]::new($stream)
$writer.WriteBytes($buffer.ToArray())
$null = Wait-Operation ($writer.StoreAsync()) ([uint32])
$null = $writer.DetachStream()
$stream.Seek(0)
$decoder = Wait-Operation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Wait-Operation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$result = Wait-Operation ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
$rows = @(foreach ($line in $result.Lines) {
    $words = @(foreach ($word in $line.Words) {
        $r = $word.BoundingRect
        ,@($word.Text, [int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height)
    })
    ,$words
})
[Console]::Write((ConvertTo-Json -InputObject $rows -Depth 5 -Compress))
"""

_SCRIPT = base64.b64encode(_PS.encode("utf-16-le")).decode("ascii")
PLACES = {3: ("左", "中", "右"), 4: ("最左", "左二", "右二", "最右")}
_INNER = .66 / .77  # 裁图按四张牌的宽度取，三张牌只占中间这一段
_VIEW = .78  # 裁图占画面高度的比例，和 base.AUGMENT_CROP_BOX 一致
_TITLE = 443  # 下面都按 1080 高的画面量：牌名中心的高度
_SLOTS = (-553, -184, 184, 552, -391, 0, 391)  # 前四个是四张牌，后三个是三张牌，离画面中线的距离
_CELL = (330, 76)
_GRADES = ("首选", "不错", "一般", "少选")


def _ocr(png: bytes, timeout: float):
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", _SCRIPT],
        input=png, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
        timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return json.loads(result.stdout.decode("utf-8-sig"))


def _key(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).split()).casefold()


def _match(lines, size, augments) -> list[str]:
    """每列必须识别出唯一的完整标题，同时验证行高、中心和三列的间距。"""
    width, height = size
    names = {}
    for name in augments:
        k = _key(name)
        if len(k) >= 2:
            names[k] = name if k not in names else None
    matches = [[], [], []]
    for words in lines:
        cols = [[], [], []]
        for word, x, y, w, h in words:
            if w <= 0 or h <= 0 or x < 0 or x + w > width + 1 or y < 0 or y + h > height + 1:
                return []
            col = min(2, int(3 * (x + w / 2) / width))
            cols[col].append((x, y, w, h, word))
        for i, group in enumerate(cols):
            if not group:
                continue
            group.sort()
            name = names.get(_key("".join(w[4] for w in group)))
            if not name:
                continue
            left = min(w[0] for w in group)
            right = max(w[0] + w[2] for w in group)
            top = min(w[1] for w in group)
            bottom = max(w[1] + w[3] for w in group)
            cx, cy, dy = (left + right) / (2 * width), (top + bottom) / (2 * height), (bottom - top) / height
            if abs(cx - (i + .5) / 3) > .105 or not .09 < cy < .82 or not .015 <= dy <= .105:
                continue
            matches[i].append((name, cx, cy, dy))
    if any(len(row) != 1 for row in matches):
        return []
    found, xs, ys, sizes = zip(*(row[0] for row in matches))
    if len(set(found)) != 3 or max(ys) - min(ys) > .035 or max(sizes) > min(sizes) * 1.65:
        return []
    if abs(xs[1] - .5) > .065 or abs(xs[0] + xs[2] - 2 * xs[1]) > .075:
        return []
    return list(found)


def _strips(gray: Image.Image) -> Image.Image:
    """只取牌名那一条，四张的四个位置和三张的三个位置上下排好再读。

    整块牌面一起读时，Windows 文字识别常常漏掉牌名；只读标题就稳定。
    位置按画面高度算，以画面中线为准，所以 1080p、1440p 和带鱼屏通用。
    """
    u = gray.height / _VIEW / 1080
    cell, gap = (_CELL[0] * 2, _CELL[1] * 2), 40
    sheet = Image.new("L", (cell[0] + 2 * gap, len(_SLOTS) * (cell[1] + gap) + gap), 255)
    for i, dx in enumerate(_SLOTS):
        x, y = gray.width / 2 + (dx - _CELL[0] / 2) * u, (_TITLE - _CELL[1] / 2 - 108) * u
        box = tuple(round(v) for v in (x, y, x + _CELL[0] * u, y + _CELL[1] * u))
        sheet.paste(gray.crop(box).resize(cell, Image.Resampling.BICUBIC), (gap, gap + i * (cell[1] + gap)))
    return sheet


def _match_strips(lines, size, augments) -> list[str]:
    """每一格只能有一个完整牌名，而且要在格子中间。四格全中是四张，三格全中是三张，否则不猜。"""
    names = {}
    for name in augments:
        k = _key(name)
        if len(k) >= 2:
            names[k] = name if k not in names else None
    n, step = len(_SLOTS), _CELL[1] * 2 + 40
    rows = [[] for _ in range(n)]
    for words in lines:
        words = sorted(words, key=lambda w: w[1])
        name = names.get(_key("".join(w[0] for w in words)))
        if not name:
            continue
        mid = (words[0][1] + words[-1][1] + words[-1][3]) / 2
        y = sum(w[2] + w[4] / 2 for w in words) / len(words)
        if abs(mid / size[0] - .5) < .2:
            rows[max(0, min(n - 1, int((y - 20) / step)))].append(name)
    for part, other in ((rows[:4], rows[4:]), (rows[4:], rows[:4])):
        got = [r[0] for r in part if len(r) == 1]
        if len(got) == len(part) and len(set(got)) == len(got) and not any(other):
            return got
    return []


_diag=threading.local()

def failure():
    return getattr(_diag,"reason","本机没认全牌面")

def recognize(img: Image.Image, augments: dict[str, str], timeout: float = 2.4) -> list[str]:
    """从左到右返回三张或四张牌的官方名称。失败、超时或存在歧义时不猜。"""
    _diag.reason="本机没认全牌面"
    try:
        if os.name != "nt" or not augments or not math.isfinite(timeout) or timeout <= 0:
            return []
        until = time.monotonic() + timeout
        w, h = img.size
        if w < 480 or h < 240 or not 1.05 < w / h < 3 or w * h > 18_000_000:
            return []
        gray = img.convert("L")
        if gray.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)) < 128:
            gray = ImageOps.invert(gray)
        def read(pic):
            left = until - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired("OCR", timeout)
            buf = io.BytesIO()
            pic.save(buf, format="PNG", compress_level=1)
            return _ocr(buf.getvalue(), left)

        sheet = _strips(gray)
        names = _match_strips(read(sheet), sheet.size, augments)
        if not names:  # 牌的位置和平时不一样时，再用以前读三张的办法试一次
            off = round(w * (1 - _INNER) / 2)
            mid = gray.crop((off, 0, w - off, h))
            target = max(1620, min(1900, mid.width))
            mid = mid.resize((target, round(h * target / mid.width)), Image.Resampling.BICUBIC)
            names = _match(read(mid), mid.size, augments)
        if time.monotonic() <= until:return names
        _diag.reason="本机识别超时"
    except subprocess.TimeoutExpired:
        _diag.reason="本机识别超时"
    except subprocess.CalledProcessError as exc:
        _diag.reason="Windows 简体中文 OCR 不可用" if exc.returncode==2 else "本机文字识别未能启动"
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        _diag.reason="本机文字识别失败"
    return []


def rank(names: list[str], champion_key: int, ref) -> list[dict]:
    """仅当每张都有充足样本且有区分度时给出比较，同行按原始位置稳定排序。"""
    if len(names) not in PLACES or not all(isinstance(n, str) and n for n in names) or len(set(names)) != len(names):
        return []
    rows = []
    for name, pos in zip(names, PLACES[len(names)]):
        try:
            raw = ref.grade(champion_key, name) or {}
            n = max(0, int(raw.get("n", 0)))
            grade = raw.get("all")
            enough = n >= 3000 and not raw.get("few", True) and grade in _GRADES
            stat = {"all": grade, "n": n, "few": False,
                    "high": raw["high"] if raw.get("high") in _GRADES else ""} if enough else {}
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
            stat = {}
        rows.append({"name": name, "position": pos, "stat": stat})
    scores = [_GRADES.index(r["stat"]["all"]) for r in rows if r["stat"]]
    compare = len(scores) == len(names) and scores.count(min(scores)) == 1
    if compare:
        rows.sort(key=lambda r: _GRADES.index(r["stat"]["all"]))
    for r in rows:
        r["confident"] = compare
        r["grade"] = r["stat"]["all"] if compare else ("中间" if r["position"] == "中" else r["position"] + "侧" if len(names) == 3 else r["position"])
        r["why"] = ("中间" if r["position"] == "中" else r["position"] + "边" if len(names) == 3 else r["position"]) + (
            " · 按该英雄的历史选择倾向排序" if compare else " · 暂不排序，等待教练分析")
    return rows
