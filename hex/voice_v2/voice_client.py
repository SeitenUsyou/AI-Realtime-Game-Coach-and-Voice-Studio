"""连续播放客户端：边收边放，一句话中间没有停顿。只用 Python 自带的库，任何 Python 3.8+ 都能直接用。

    from voice_client import speak
    speak("http://127.0.0.1:9886", {"text": "…", "spk_audio_prompt": r"…wav"})
"""
import ctypes
import io
import json
import queue
import threading
import time
import urllib.error
import urllib.request
import wave

LEAD = 0.12  # 开口前先攒 0.12 秒，防止偶发卡顿


class WaveOut:
    """Windows 自带的 waveOut，48 kHz 单声道 16 位。"""

    class _Hdr(ctypes.Structure):
        _fields_ = [("data", ctypes.c_void_p), ("length", ctypes.c_uint32), ("recorded", ctypes.c_uint32),
                    ("user", ctypes.c_void_p), ("flags", ctypes.c_uint32), ("loops", ctypes.c_uint32),
                    ("next", ctypes.c_void_p), ("reserved", ctypes.c_void_p)]

    class _Fmt(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("tag", ctypes.c_uint16), ("channels", ctypes.c_uint16), ("rate", ctypes.c_uint32),
                    ("bytes_per_sec", ctypes.c_uint32), ("align", ctypes.c_uint16), ("bits", ctypes.c_uint16),
                    ("extra", ctypes.c_uint16)]

    def __init__(self, rate):
        self.mm = ctypes.WinDLL("winmm")
        self.h = ctypes.c_void_p()
        fmt = self._Fmt(1, 1, rate, rate * 2, 2, 16, 0)
        self.mm.waveOutOpen.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        for f in ("waveOutPrepareHeader", "waveOutWrite", "waveOutUnprepareHeader"):
            getattr(self.mm, f).argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        for f in ("waveOutReset", "waveOutClose"):
            getattr(self.mm, f).argtypes = [ctypes.c_void_p]
        err = self.mm.waveOutOpen(ctypes.byref(self.h), 0xFFFFFFFF, ctypes.byref(fmt), None, None, 0)
        if err:
            raise OSError(f"打不开声卡（waveOut {err}）")
        self.live = []

    def _free(self):
        size = ctypes.sizeof(self._Hdr)
        while self.live and self.live[0][0].flags & 1:  # WHDR_DONE
            self.mm.waveOutUnprepareHeader(self.h, ctypes.byref(self.live[0][0]), size)
            self.live.pop(0)

    def write(self, data):
        self._free()
        buf = ctypes.create_string_buffer(data, len(data))
        hdr = self._Hdr(ctypes.addressof(buf), len(data))
        size = ctypes.sizeof(self._Hdr)
        err = self.mm.waveOutPrepareHeader(self.h, ctypes.byref(hdr), size)
        if err:
            raise OSError(f"音频设备无法准备缓冲区（waveOut {err}）")
        err = self.mm.waveOutWrite(self.h, ctypes.byref(hdr), size)
        if err:
            self.mm.waveOutUnprepareHeader(self.h, ctypes.byref(hdr), size)
            raise OSError(f"音频设备已断开或忙碌（waveOut {err}）")
        self.live.append((hdr, buf))

    def busy(self):
        self._free()
        return bool(self.live)

    def close(self, now=False):
        if now:
            self.mm.waveOutReset(self.h)
        self._free()
        self.mm.waveOutClose(self.h)


def _post(url, body, timeout):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 本机请求不走系统代理
    return opener.open(req, timeout=timeout)


class _Whole:
    """旧版服务没有 /stream：取整段 WAV，装成同样的样子来播。"""

    def __init__(self, server, payload, timeout):
        with _post(server + "/tts", payload, timeout) as r, wave.open(io.BytesIO(r.read())) as w:
            assert w.getnchannels() == 1 and w.getsampwidth() == 2, "旧服务的 WAV 格式不对"
            self.headers = {"X-Sample-Rate": w.getframerate()}
            self.pcm = io.BytesIO(w.readframes(w.getnframes()))
        self.read1 = self.pcm.read

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def _open(server, payload, timeout):
    try:
        return _post(server + "/stream", payload, timeout)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return _Whole(server, payload, timeout)


def _fetch(r, inbox):
    try:
        with r:
            while True:
                part = r.read1(65536)
                inbox.put(part)
                if not part:
                    return
    except Exception as e:
        inbox.put(e)


def speak(server, payload, should_stop=lambda: False, sink=WaveOut, timeout=60, on_start=None):
    """播完才返回。结果：{ok, stopped, first_ms, seconds, gap（句中断了几秒）, error}；不会抛异常。"""
    t0 = time.monotonic()
    res = {"ok": False, "stopped": False, "first_ms": 0, "seconds": 0.0, "gap": 0.0, "error": ""}
    out = None
    try:
        r = _open(server, payload, timeout)
        rate = int(r.headers.get("X-Sample-Rate", 48000))
        hold, total = b"", 0
        inbox = queue.Queue()
        threading.Thread(target=_fetch, args=(r, inbox), daemon=True).start()
        while not should_stop():
            try:
                part = inbox.get(timeout=0.03)
            except queue.Empty:
                continue            # 等下一段时也随时能停
            if isinstance(part, Exception):
                raise part
            hold += part
            if out is None and part and len(hold) < rate * 2 * LEAD:
                continue
            n = len(hold) & ~1
            if n:
                if out is None:
                    out, ends = sink(rate), time.monotonic()
                    res["first_ms"] = max(1, int((time.monotonic() - t0) * 1000))
                    if on_start:
                        on_start(res["first_ms"])
                now = time.monotonic()
                res["gap"] += max(0.0, now - ends)
                ends = max(ends, now) + n / 2 / rate
                out.write(hold[:n])
                total += n
                hold = hold[n:]
            if not part:
                break
        res["seconds"], res["gap"] = total / 2 / rate, round(res["gap"], 2)
        if out is not None and not should_stop():
            _wait(out, should_stop)
        res["stopped"] = bool(should_stop())
        res["ok"] = total > 0
        if not total and not res["stopped"]:
            res["error"] = "没有收到声音"
    except urllib.error.HTTPError as e:
        res["error"] = f"语音服务返回 HTTP {e.code}: {e.read()[:160].decode('utf-8', 'replace')}"
    except Exception as e:
        res["error"] = f"{type(e).__name__}: {e}"
    if out is not None:
        out.close(now=res["stopped"] or not res["ok"])
    if res["stopped"]:
        try:
            _post(server + "/cancel", {}, 2).close()
        except Exception:
            pass
    return res


def _wait(out, should_stop):
    if hasattr(out, "drain"):
        out.drain()
        return
    while out.busy() and not should_stop():
        time.sleep(0.02)
