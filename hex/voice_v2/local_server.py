"""Windows client leases. The separate role engine is managed by the user."""
import os, ctypes

_WINDOWS_EVENT = r"Local\LoLCoach_IndexTTS25_clients_9886"


_SERVER_EVENT = _WINDOWS_EVENT + "_model_worker_v38"


class ClientPresence:
    """每个使用语音的桌面程序持有一个同名事件句柄，崩溃后 Windows 自动回收。

    服务本身不持有句柄。最后一位用户退出后它才自行关闭，即使先退出的是启动者。
    """

    def __init__(self, name=None):
        self.name = name or _WINDOWS_EVENT
        self.handle = None
        if os.name == "nt":
            self.api = ctypes.WinDLL("kernel32", use_last_error=True)
            self.api.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
            self.api.CreateEventW.restype = ctypes.c_void_p
            self.api.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
            self.api.OpenEventW.restype = ctypes.c_void_p
            self.api.CloseHandle.argtypes = [ctypes.c_void_p]
            self.api.CloseHandle.restype = ctypes.c_int

    def acquire(self):
        if os.name == "nt" and not self.handle:
            self.handle = self.api.CreateEventW(self._shared(), True, False, self.name)
            if not self.handle:
                raise ctypes.WinError(ctypes.get_last_error())

    @staticmethod
    def _shared():
        """教练用管理员启动时，让同一个人用普通权限开的语音伴侣也能登记。做不成就用系统默认。"""
        class Attributes(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint32), ("descriptor", ctypes.c_void_p), ("inherit", ctypes.c_int)]
        try:
            make = ctypes.WinDLL("advapi32").ConvertStringSecurityDescriptorToSecurityDescriptorW
            make.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
            made = ctypes.c_void_p()
            if make("D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;IU)S:(ML;;NW;;;ME)", 1, ctypes.byref(made), None):
                return ctypes.byref(Attributes(ctypes.sizeof(Attributes), made, False))
        except (AttributeError, OSError):
            pass
        return None

    def release(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None

    def active(self):
        if os.name != "nt":
            return False
        handle = self.api.OpenEventW(0x00100000, False, self.name)  # SYNCHRONIZE
        if not handle:
            # 不可访问时不能认定客户端已经退出。
            return ctypes.get_last_error() != 2
        self.api.CloseHandle(handle)
        return True


def worker_active():
    # This handle lives in the interpreter that allocates VRAM, not its venv launcher.
    return ClientPresence(_SERVER_EVENT).active()
