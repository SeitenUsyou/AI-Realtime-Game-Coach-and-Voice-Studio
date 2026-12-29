# -*- coding: utf-8 -*-
"""Public speech profiles. Private runtime state is isolated from both the assets and the studio."""
from __future__ import annotations

import ctypes
import io
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests
import urllib3
if __package__:
    from . import coach_memory
else:
    import coach_memory
try:
    from voice_v2.local_server import ClientPresence, worker_active
except ModuleNotFoundError:
    # 内嵌 Python 可能只把 voice_v2 子目录加入 sys.path。
    from local_server import ClientPresence, worker_active

try:
    import winsound
except ImportError:  # 只有在非 Windows 上跑测试时才会走到这里
    winsound = None

IS_WIN = sys.platform == "win32"
UI_CFG: Dict[str, Any] = {}
log_event: Callable[[str, str, str], None] = lambda cat, level, msg: None

HTTP_SCHEME = "http"
HTTPS_SCHEME = "https"

INDEXTTS_HOST = "127.0.0.1"
INDEXTTS_PORT = 9886
INDEXTTS_URL = f"{HTTP_SCHEME}://{INDEXTTS_HOST}:{INDEXTTS_PORT}"
FULL_MAX_WIDTH = 1600
AUGMENT_CROP_BOX = (0.115, 0.10, 0.885, 0.88)  # 四张牌一排比三张宽，左右都要装下
OUT_DIR = (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AI Game Coach" / "Hex")
ASSETS = Path(sys.executable).resolve().parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parents[2]
PENDING_MATCHES_PATH = OUT_DIR / "data" / "pending.json"
MEMORY_PATH = OUT_DIR / "data" / "memory.json"
_PROFILES = {
    'claude': ('策士', '战术拆解', '#f6a96d'),
    'gpt': ('参谋', '全局判断', '#5be1cd'),
    'grok': ('锐眼', '机会提醒', '#e6c5fc'),
    'gemini': ('向导', '新手陪练', '#90b8ff'),
    'deepseek': ('复盘员', '冷静复盘', '#9fc4fa'),
    'qwen': ('搭档', '操作提示', '#e0adf8'),
    'kimi': ('哨兵', '生存提醒', '#f8d174'),
}
CHARACTERS = [
    dict(id=key, name=name, role=role, badge=name[:1], accent=accent, accent_soft=accent+"20",
         presets={letter:(f"参考音 {letter}", str(ASSETS / "voices" / key / (letter+".wav")), "")
                  for letter in "ABC"})
    for key,(name,role,accent) in _PROFILES.items()
]
CHAR_MAP = {c["id"]: c for c in CHARACTERS}

_local_http = requests.Session()
_local_http.trust_env = False


def beep(freq: int = 860, duration_ms: int = 40) -> None:
    try:
        winsound.Beep(freq, duration_ms)
    except (RuntimeError, AttributeError):
        pass


def is_port_open(host: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


_engine_lock = threading.RLock()
_clients = ClientPresence()
_owned: Dict[int, subprocess.Popen] = {}


def index_ready(timeout: float = 0.5) -> bool:
    """只把已完成加载的本机 IndexTTS 识别为可发送文本的语音服务。"""
    try:
        r = _local_http.get(INDEXTTS_URL + "/health", timeout=timeout, allow_redirects=False)
        if r.status_code != 200:
            return False
        info = r.json()
        return isinstance(info, dict) and all(info.get(k) is True for k in ("ok", "loaded", "ckpt_exists"))
    except (requests.RequestException, ValueError, OSError):
        return False


def _owns(port: int) -> bool:
    proc = _owned.get(port)
    if proc is None:
        return False
    if proc.poll() is None:
        return True
    _owned.pop(port, None)
    return False


def _stop_owned(port: int) -> bool:
    """只使用创建时拿到的进程句柄，不以 PID 或端口另找进程。"""
    if not _owns(port):
        return True
    proc = _owned[port]
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except (OSError, subprocess.TimeoutExpired) as exc:
        if proc.poll() is None:
            log_event("语音", "WARN", f"本次启动的语音引擎未能退出：{exc}")
            return False
    _owned.pop(port, None)
    return True


def stop_local_tts_server() -> None:
    with _engine_lock:
        _clients.release()
        if _clients.active():
            # 教练或伴侣仍在使用。最后一个客户端退出后由 local_server 自行回收。
            _owned.clear()
            return
        for port in tuple(_owned):
            _stop_owned(port)


# The user can leave the model while it is loading, including when the companion
# originally started it. A released lease alone is not evidence of process exit.
_release = {"state":"idle","message":"本次未启动本地模型"}
_release_generation = 0


def has_index_clients():
    return _clients.active() or worker_active()


def release_info():
    return dict(_release)


def _set_release(state, message):
    global _release
    _release = dict(state=state, message=message)
    return release_info()


def _detached_check(ticket, owned, borrowed):
    with _engine_lock:
        if ticket != _release_generation:
            return True
        shared = _clients.active()
        if shared:
            _set_release("shared", "教练已断开，其他窗口仍登记使用 IndexTTS")
            return False
        alive = _owns(INDEXTTS_PORT)
        worker = worker_active()
        listening = is_port_open(INDEXTTS_HOST, INDEXTTS_PORT, timeout=.10)
        if not (alive or worker or listening):
            if owned:
                _set_release("released", "已确认本机 IndexTTS 进程退出")
            elif borrowed:
                _set_release("detached", "已断开共享服务，端口已关闭")
            else:
                _set_release("idle", "本次未启动本地模型")
            return True
        if not alive and not worker:
            _set_release("external", "已断开，原服务端口仍占用，未结束外部进程")
            return False
        return False


def detach_index():
    """Release even a borrowed client. Never scan or kill a process by port or PID."""
    global _release_generation
    with _engine_lock:
        _release_generation += 1
        ticket = _release_generation
        owned = _owns(INDEXTTS_PORT)
        borrowed = bool(_clients.handle) and not owned
        _clients.release()
        _set_release("releasing", "正在释放 IndexTTS，等待进程退出")
        if _detached_check(ticket, owned, borrowed):
            return release_info()

    def observe():
        # Give the managed server time to stop itself after the last client.
        since = time.monotonic()
        forced = False
        while True:
            time.sleep(.4 if time.monotonic()-since < 10 else 2)
            if _detached_check(ticket, owned, borrowed):
                return
            with _engine_lock:
                if ticket != _release_generation:
                    return
                if _clients.active():
                    since = time.monotonic()
                    continue
                if time.monotonic()-since < 9:
                    if _release["state"]=="shared":
                        _set_release("releasing", "最后一个窗口已离开，等待模型退出")
                    continue
                if owned and not forced and _owns(INDEXTTS_PORT) and not _clients.active():
                    forced = True
                    _stop_owned(INDEXTTS_PORT)
                    continue
                if _release["state"]!="external":
                    _set_release("unconfirmed", "尚未确认模型退出，请检查语音伴侣或重查占用")
                return
    threading.Thread(target=observe, name="index-release", daemon=True).start()
    return release_info()


def _ensure_engine(restart: bool) -> Dict[str, Any]:
    name, port, host = "IndexTTS-2.5", INDEXTTS_PORT, INDEXTTS_HOST
    owns = _owns(port)
    if restart and owns:
        _clients.release()
        shared = _clients.active()
        _clients.acquire()
        if shared:
            return dict(ok=True, owned=True, ready=index_ready(), message="另一窗口也在使用语音，沿用当前服务")
        if not _stop_owned(port):
            return dict(ok=False, owned=True, ready=False, message=f"{name} 仍在运行，已取消重启")
        owns = False
    if is_port_open(host, port, timeout=0.25):
        if not index_ready():
            return dict(ok=False, owned=owns, ready=False, message=f"{port} 已占用，未检测到就绪的 {name}，未启动第二个实例")
        msg = "已就绪" if owns else "已连接已有服务，不会随本窗口退出"
        if restart and not owns:
            msg = "沿用已有服务，未执行重启"
        return dict(ok=True, owned=owns, ready=True, message=f"{name}（{port}）{msg}")
    if owns:
        return dict(ok=True, owned=True, ready=False, message=f"{name} 正在加载，请稍候")

    return dict(ok=False,owned=False,ready=False,
                message="请先用 03 启动本地角色引擎，或选择哔哔字幕。外部引擎须在其窗口关闭。")


def ensure_indextts_server(restart: bool = False) -> Dict[str, Any]:
    global _release_generation
    with _engine_lock:
        _release_generation += 1
        _set_release("local","使用本地 IndexTTS 2.5")
        try:
            _clients.acquire()
            result = _ensure_engine(restart)
        except OSError as exc:
            result = dict(ok=False, owned=False, ready=False, message=f"无法登记语音客户端：{exc}")
        if not result["ok"] and not result["owned"]:
            _clients.release()
            _set_release("paused" if result.get("pressure") else "unconfirmed", result["message"])
        return result


def ensure_local_tts_server(restart: bool = False) -> Dict[str, Any]:
    """兼容早期调用名称；当前版本只启动 IndexTTS 2.5。"""
    return ensure_indextts_server(restart=restart)


def get_active_ref() -> tuple[str, str]:
    cid = UI_CFG.get("char_id", "gemini")
    pre = UI_CFG.get("preset", "C")
    char = CHAR_MAP.get(cid, CHAR_MAP["gemini"])
    _, wav_path, prompt_text = char["presets"].get(pre, char["presets"]["A"])
    return wav_path, prompt_text
