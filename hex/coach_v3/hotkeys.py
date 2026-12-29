"""仅处理副屏教练的 F6、F7、F8。注册、读取消息和注销全部由同一个线程执行。"""
from __future__ import annotations

import ctypes
import os
import threading
import time


KEYS = {0x75: ("F6", "ask"), 0x76: ("F7", "augment"), 0x77: ("F8", "voice")}
SYSTEM, POLL = "系统热键", "轮询"
DUAL = "系统热键 + 轮询"
RETRY = 10.0
FOCUS_INTERVAL = .25
INTERVAL = 0.012
DEBOUNCE = .22  # 与主程序对同一动作的去重窗口一致
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
MOD_NOREPEAT, PM_REMOVE = 0x4000, 1
ID_BASE = 0x3100


class _Windows:
    """只在实际工作线程中加载 Win32。模块导入和读取状态都不接触键盘。"""

    def __init__(self):
        from ctypes import wintypes as w

        class Message(ctypes.Structure):
            _fields_ = [("hwnd", w.HWND), ("message", w.UINT), ("wParam", w.WPARAM),
                        ("lParam", w.LPARAM), ("time", w.DWORD), ("pt", w.POINT),
                        ("lPrivate", w.DWORD)]

        self.msg = Message()
        self._tick = ctypes.WinDLL("kernel32").GetTickCount
        self._tick.restype = w.DWORD
        self.message_age = 0.0
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        for name, inputs, output in (
            ("RegisterHotKey", [w.HWND, ctypes.c_int, w.UINT, w.UINT], w.BOOL),
            ("UnregisterHotKey", [w.HWND, ctypes.c_int], w.BOOL),
            ("PeekMessageW", [ctypes.POINTER(Message), w.HWND, w.UINT, w.UINT, w.UINT], w.BOOL),
            ("GetAsyncKeyState", [ctypes.c_int], ctypes.c_short),
        ):
            fn = getattr(self.user, name)
            fn.argtypes, fn.restype = inputs, output

    def admin(self):
        return bool(ctypes.WinDLL("shell32").IsUserAnAdmin())

    def register(self, vk):
        ctypes.set_last_error(0)
        if self.user.RegisterHotKey(None, ID_BASE + vk, MOD_NOREPEAT, vk):
            return 0
        return ctypes.get_last_error() or -1

    def unregister(self, vk):
        if not self.user.UnregisterHotKey(None, ID_BASE + vk):
            code = ctypes.get_last_error()
            if code != 1419:  # ERROR_HOTKEY_NOT_REGISTERED
                raise OSError(code, "注销热键失败")

    def state(self, vk):
        return self.user.GetAsyncKeyState(vk)

    def messages(self):
        # 只取线程消息中的 WM_HOTKEY。限量处理，避免消息过多影响退出和重试。
        for _ in range(64):
            if not self.user.PeekMessageW(ctypes.byref(self.msg), -1, WM_HOTKEY, WM_HOTKEY, PM_REMOVE):
                return
            if self.msg.message == WM_QUIT:
                yield None
                return
            vk = self.msg.wParam - ID_BASE
            if vk in KEYS and (self.msg.lParam >> 16) & 0xFFFF == vk:
                # MSG.time 与 GetTickCount 使用同一 32 位时间基准。识别线程忙时
                # 迟到的消息，避免刚才轮询过的按键在恢复后再次触发。
                if hasattr(self, "_tick"):
                    self.message_age = ((self._tick() - self.msg.time) & 0xffffffff) / 1000
                yield vk


class Manager:
    def __init__(self, backend=None, clock=time.monotonic):
        self._backend = backend
        self._clock = clock
        self._lock = threading.Lock()
        self._worker = threading.Lock()
        self._running = self._admin = False
        self._sources = {key: "未启动" for key, _ in KEYS.values()}
        self._errors = {}
        self._last_key = self._last_at = self._last_source = ""
        self._game_front = self._last_game_front = None
        self._counts = {key: dict(total=0, system=0, poll=0, game_front=0, other=0, unknown=0)
                        for key, _ in KEYS.values()}

    def snapshot(self):
        with self._lock:
            return {"admin": self._admin, "running": self._running,
                    "keys": dict(self._sources), "errors": dict(self._errors),
                    "last_key": self._last_key, "last_at": self._last_at,
                    "last_source": self._last_source, "game_front": self._game_front,
                    "last_game_front": self._last_game_front,
                    "counts": {key: dict(values) for key, values in self._counts.items()}}

    def _error(self, name, reason=""):
        with self._lock:
            if reason:
                self._errors[name] = reason
            else:
                self._errors.pop(name, None)

    def _source(self, vk, source):
        with self._lock:
            self._sources[KEYS[vk][0]] = source

    def _sample_front(self, foreground):
        value = None
        if foreground is not None:
            try:
                result = foreground()
                value = None if result is None else bool(result)
                self._error("游戏前台")
            except Exception as exc:
                self._error("游戏前台", f"暂时无法确认游戏窗口（{type(exc).__name__}）")
        with self._lock:
            self._game_front = value
        return value

    def _fire(self, vk, source, callback, front):
        key, action = KEYS[vk]
        with self._lock:
            self._last_key, self._last_source = key, source
            self._last_at = time.strftime("%H:%M:%S")
            self._last_game_front = front
            counts = self._counts[key]
            counts["total"] += 1
            counts["system" if source == SYSTEM else "poll"] += 1
            counts["unknown" if front is None else "game_front" if front else "other"] += 1
        try:
            callback(action, source)
            self._error(key + "回调")
        except Exception as exc:
            self._error(key + "回调", f"处理失败（{type(exc).__name__}），可重新按键")

    def loop(self, stop_event, playing, callback, foreground=None):
        """注册成功后也轮询三个键。同一轮的消息与按键边沿合并，按住不重复。"""
        if not self._worker.acquire(False):
            return
        backend = self._backend
        registered, retry, down, last = set(), {}, {}, {}
        active, front, next_focus = False, None, 0.

        def release():
            for vk in tuple(registered):
                try:
                    backend.unregister(vk)
                except Exception as exc:
                    self._error(KEYS[vk][0], f"注销失败（{type(exc).__name__}）")
                    continue
                registered.remove(vk)
                down.pop(vk, None)  # 首次轮询只记录基线，防止持续按住时再次触发。
                self._error(KEYS[vk][0])

        try:
            if backend is None:
                if os.name != "nt":
                    self._error("系统", "系统热键仅支持 Windows")
                    return
                backend = _Windows()
            try:
                admin = bool(backend.admin())
            except Exception:
                admin = False
            with self._lock:
                self._running, self._admin = True, admin
                self._errors.clear()
                self._sources = {key: POLL for key, _ in KEYS.values()}
            while not stop_event.is_set():
                try:
                    in_game = bool(playing())
                    self._error("对局")
                except Exception as exc:
                    self._error("对局", f"暂时读不到对局状态（{type(exc).__name__}）")
                    in_game = False

                if active != in_game:
                    active = in_game
                    retry.clear()
                    next_focus = 0.
                    if not active:
                        front = self._sample_front(None)
                        self._error("游戏前台")
                        for key, _ in KEYS.values():
                            self._error(key)
                if not active and registered:
                    release()
                now = self._clock()
                # 先收集一轮状态再派发，避免回调耗时把同一次按键拆成两个动作。
                edges, held = {}, set()
                for vk, (name, _) in KEYS.items():
                    # 已按住时先等松开，再从轮询切换到注册，避免旧按键的重复消息。
                    if active and vk not in registered and now >= retry.get(vk, 0) and not down.get(vk, False):
                        try:
                            code = backend.register(vk)
                        except Exception:
                            code = -1
                        if not code:
                            registered.add(vk)
                            self._error(name)
                        else:
                            retry[vk] = now + RETRY
                            reason = "被其他程序占用" if code == 1409 else f"注册失败（{code}）"
                            self._error(name, reason + "，使用轮询，10 秒后重试")
                    self._source(vk, DUAL if active and vk in registered else POLL)
                    try:
                        state = backend.state(vk)
                        self._error(name + "轮询")
                    except Exception as exc:
                        self._error(name + "轮询", f"轮询失败（{type(exc).__name__}）")
                        down.pop(vk, None)
                        self._source(vk, SYSTEM if vk in registered else "轮询不可用")
                        continue
                    was = down.get(vk)
                    down[vk] = bool(state & 0x8000)
                    if was is True:
                        held.add(vk)
                    elif was is False and (down[vk] or state & 1):
                        # 高位检测按下边沿，低位只在上轮已松开时补短按。
                        edges[vk] = POLL

                # 离开对局也清空已经进入消息队列的旧热键，不派发到下一局。
                for vk in backend.messages():
                    if vk is None or stop_event.is_set():
                        return
                    if not active or vk not in registered or vk in held:
                        continue
                    # 只合并仍与这次按键有关的消息。长时间卡住时保留新一次真实边沿。
                    age = getattr(backend, "message_age", 0.)
                    if age > 1.0 or now - age - last.get(vk, -10.) < DEBOUNCE:
                        continue
                    edges[vk] = SYSTEM

                fresh = [vk for vk in edges if now - last.get(vk, -10.) >= DEBOUNCE]
                if active and (fresh or now >= next_focus):
                    front = self._sample_front(foreground)
                    next_focus = now + FOCUS_INTERVAL
                for vk in fresh:
                    if stop_event.is_set():
                        return
                    last[vk] = now
                    self._fire(vk, edges[vk], callback, front)
                if stop_event.wait(INTERVAL):
                    break
        except Exception as exc:
            self._error("系统", f"热键线程遇到异常（{type(exc).__name__}）")
        finally:
            release()
            with self._lock:
                self._running = False
                self._game_front = None
                self._sources = {key: "已停止" for key, _ in KEYS.values()}
            self._worker.release()
