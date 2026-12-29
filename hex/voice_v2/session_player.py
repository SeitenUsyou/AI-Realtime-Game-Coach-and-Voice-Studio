"""单次播报独占一个 HTTP 响应；停止只结束本机播放并关闭这条响应。"""
from __future__ import annotations

import queue
import threading
import time
import urllib.error

if __package__:
    from .voice_client import LEAD, WaveOut, _open, _wait
else:
    from voice_client import LEAD, WaveOut, _open, _wait


def _receive(server, payload, timeout, inbox, stop):
    """读网络与播放分离，等首块时也能打断。退出后不再请求新音频。"""
    def put(item):
        while not stop.is_set():
            try:
                inbox.put(item, timeout=0.05)
                return True
            except queue.Full:
                continue
        return False

    try:
        if stop.is_set():
            return
        with _open(server, payload, timeout) as response:
            rate = int(response.headers.get("X-Sample-Rate", 48000))
            if not put(rate):
                return
            while not stop.is_set():
                chunk = response.read1(65536)
                if not put(chunk) or not chunk:
                    break
    except urllib.error.HTTPError as exc:
        exc.close()
        put(RuntimeError(f"语音服务返回 HTTP {exc.code}"))
    except Exception as exc:
        put(exc)


def speak(server, payload, should_stop=lambda: False, sink=WaveOut, timeout=60, on_start=None, *, receiver=None, first_timeout=None, collect=None):
    """与 voice_client.speak 同接口，不调用会同时打断其他客户端的全局取消接口。"""
    t0 = time.monotonic()
    res = dict(ok=False, stopped=False, first_ms=0, seconds=0.0, gap=0.0, error="")
    if should_stop():
        res["stopped"] = True
        return res
    inbox, ended = queue.Queue(maxsize=8), threading.Event()
    threading.Thread(target=receiver or _receive, args=(server, payload, timeout, inbox, ended), daemon=True).start()
    sound, rate, written, buffered = None, 0, 0, b""
    try:
        while not should_stop():
            if first_timeout and not written and time.monotonic()-t0>=first_timeout:
                res["error"]="云端首段语音超时"
                break
            try:
                part = inbox.get(timeout=0.025)
            except queue.Empty:
                continue
            if isinstance(part, Exception):
                raise part
            if not rate:
                if not 8000 <= part <= 192000:
                    raise ValueError("返回的采样率无效")
                rate = part
                continue
            buffered += part
            if sound is None and part and len(buffered) < rate * 2 * LEAD:
                continue
            n = len(buffered) & ~1
            while n and not should_stop():
                if sound is None:
                    res["device_attempted"]=True
                    sound, due = sink(rate), time.monotonic()
                if should_stop():
                    break
                n=min(n,getattr(sound,"max_block",n))
                now = time.monotonic()
                sound.write(buffered[:n])
                if collect is not None:collect.extend(buffered[:n])
                if not written:
                    res["first_ms"] = max(1, int((time.monotonic() - t0) * 1000))
                    if on_start:
                        on_start(res["first_ms"])
                res["gap"] += max(0.0, now - due)
                due = max(now, due) + n / (rate * 2)
                written += n
                buffered = buffered[n:]
                n = len(buffered) & ~1
            if should_stop():break
            if not part:
                if buffered:
                    raise ValueError("语音流提前结束，音频数据不完整")
                break
        if sound is not None and not should_stop():
            _wait(sound, should_stop)
        res["stopped"] = bool(should_stop())
        res["ok"] = written > 0
        if not written and not res["stopped"] and not res["error"]:
            res["error"] = "没有收到声音"
    except Exception as exc:
        res["stopped"]=bool(should_stop())
        res["error"] = f"{type(exc).__name__}: {exc}"
        if receiver and not written: res["before_audio"]=True
    finally:
        ended.set()
        res["seconds"] = written / (rate * 2) if rate else 0.0
        res["gap"] = round(res["gap"], 2)
        if sound is not None:
            sound.close(now=res["stopped"] or not res["ok"])
    return res
