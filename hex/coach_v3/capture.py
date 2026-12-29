"""仅截取可确认的游戏客户区。手动点击副屏按钮时，允许游戏可见但未获焦。"""
import ctypes
import os
import threading
_context=threading.local()

def front():
    return bool(_target())

def covered_by():
    return str(getattr(_context,'cover','') or '')

def failure():
    return getattr(_context,'reason','未识别到前台游戏，请切回游戏后按 F7')
from ctypes import wintypes as wt
from PIL import ImageGrab, ImageDraw

def _target():
    if os.name!="nt":
        return
    u=ctypes.WinDLL('user32')
    u.GetForegroundWindow.restype=wt.HWND
    return _inspect(u.GetForegroundWindow())

def _class(u,h):
    name=ctypes.create_unicode_buffer(256)
    return name.value if u.GetClassNameW(h,name,len(name)) else ""

def _match_game(u,h):
    if _class(u,h)!="RiotWindowClass":return False
    title=ctypes.create_unicode_buffer(256)
    if not u.GetWindowTextW(h,title,len(title)):return False
    return title.value in {"League of Legends (TM) Client","英雄联盟 (TM) 客户端"}

def _cursor_layer(u,h):
    # 分层、鼠标穿透、不抢焦点三样都有的是光标和游戏浮层（YoloMouse、显卡和 WeGame 浮层）。
    # 截图不含分层窗口，它们的内容不会进到图里。普通置顶窗口仍视为遮挡。
    flags=0x80000 | 0x20 | 0x08000000
    return (u.GetWindowLongW(h,-20)&flags)==flags

def _inspect(h):
    # 对局状态由本机 Live Client API 提供。游戏窗口只核验公开的窗口属性，
    # 绝不打开游戏进程。通过窗口句柄、所属 PID 与客户区复核是否换窗。
    u=ctypes.WinDLL("user32")
    hwnd=wt.HWND(h)
    if not h or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd) or not _match_game(u,hwnd):return
    pid=wt.DWORD()
    if not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or not pid.value:return
    rect,point=wt.RECT(),wt.POINT(0,0)
    if not u.GetClientRect(wt.HWND(h),ctypes.byref(rect)):return
    if not u.ClientToScreen(wt.HWND(h),ctypes.byref(point)):return
    w,hgt=rect.right,rect.bottom
    if w<600 or hgt<400 or w*hgt>35000000:return
    return h,pid.value,(point.x,point.y,point.x+w,point.y+hgt)

def _windows():
    """从上到下列出可见窗口边界，不读取其他窗口的标题或内容。"""
    if os.name!="nt":return []
    u=ctypes.WinDLL("user32")
    dwm=ctypes.WinDLL("dwmapi")
    entries=[]
    @ctypes.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    def visit(handle,_):
        try:
            h=wt.HWND(handle)
            if not u.IsWindowVisible(h) or u.IsIconic(h):return True
            if _cursor_layer(u,h):return True
            hidden=wt.DWORD()
            if not dwm.DwmGetWindowAttribute(h,14,ctypes.byref(hidden),ctypes.sizeof(hidden)) and hidden.value:return True
            rect=wt.RECT()
            if dwm.DwmGetWindowAttribute(h,9,ctypes.byref(rect),ctypes.sizeof(rect)):
                if not u.GetWindowRect(h,ctypes.byref(rect)):return False
            if rect.right>rect.left and rect.bottom>rect.top:
                entries.append((handle,(rect.left,rect.top,rect.right,rect.bottom)))
            return True
        except Exception:
            return False
    return entries if u.EnumWindows(visit,0) else []

def _area(box,kind,crop):
    x,y,r,b=box
    if kind!="augment":return box
    a,c,d,e=crop
    if not (0<=a<d<=1 and 0<=c<e<=1):raise ValueError("牌面超出游戏窗口")
    return x+int((r-x)*a),y+int((b-y)*c),x+int((r-x)*d),y+int((b-y)*e)

def _visible_target(kind,crop):
    windows=_windows()
    found=None
    for i,(handle,(l,t,r,b)) in enumerate(windows):
        if r-l<600 or b-t<400:continue
        game=_inspect(handle)
        if not game:continue
        if found:
            _context.reason="检测到多个游戏窗口，无法确认当前牌面"
            return None
        x,y,right,bottom=_area(game[2],kind,crop)
        cover=next((o for o,(a,v,c,d) in windows[:i] if a<right and c>x and v<bottom and d>y),None)
        if cover is not None:
            _context.reason="游戏画面被其他窗口遮挡，请移开遮挡"
            _context.cover=_class(ctypes.WinDLL("user32"),wt.HWND(cover))  # 只记窗口类名，不读标题和内容
            return None
        found=game
    if not found and not getattr(_context,'reason',''):
        _context.reason="找不到可见的英雄联盟对局窗口，请检查是否最小化"
    return found

def game_image(kind,crop,allow_visible=False):
    _context.reason="没有找到可见的游戏窗口"
    _context.cover=""
    if kind not in ("augment","augment_full","ask","opening","patrol","death","auto_game"):return None
    u=ctypes.WinDLL("user32") if os.name=="nt" else None
    prev=None
    if u and hasattr(u,"SetThreadDpiAwarenessContext"):
        u.SetThreadDpiAwarenessContext.restype=ctypes.c_void_p
        prev=u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        _context.reason=""
        resolve=lambda: _visible_target(kind,crop)
        target=resolve()
        if not target:return None
        box=_area(target[2],kind,crop)
        x,y,x2,y2=box
        w,h=x2-x,y2-y
        img=ImageGrab.grab(box,all_screens=True,include_layered_windows=False)
        if resolve()!=target or img.size!=(w,h):
            _context.reason="游戏窗口位置或遮挡发生变化，已丢弃截图"
            return None
        lo,hi=img.convert("L").resize((64,36)).getextrema()
        if hi<12 or hi-lo<5:
            _context.reason="画面为黑屏或空白，建议使用无边框窗口模式"
            return None
        if kind!="augment":
            # 遮盖默认聊天和右上角提示区；画面依旧可能包含游戏内昵称。
            draw=ImageDraw.Draw(img)
            draw.rectangle((0,int(h*.53),(int(w*.17)-1 if kind=="augment_full" else int(w*.34)),int(h*.91)),fill=0)
            draw.rectangle((int(w*(.83 if kind=="augment_full" else .78)),0,w,int(h*.36)),fill=0)
        return img
    finally:
        if prev:u.SetThreadDpiAwarenessContext(ctypes.c_void_p(prev))
