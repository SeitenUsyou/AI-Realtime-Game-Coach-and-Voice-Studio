"""Short subtitles above the game HUD. No injection, game input or screen readback."""
from __future__ import annotations
import ctypes as C
from ctypes import wintypes as W
import os
import threading
import time
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HEIGHTS=tuple(range(8,31))
SIZES=(18,21,24,27,30)
DEFAULT_HEIGHT=16
DEFAULT_SIZE=24

def compact(text):
    return ' '.join(str(text).split()).strip()[:200]

def duration(text):
    return max(3.2,min(7.5,1.55+len(compact(text))*.14))

@lru_cache(maxsize=16)
def font(px):
    return ImageFont.truetype(str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'Fonts/msyhbd.ttc'),px)

def lines(text,face,limit):
    words=compact(text)
    if not words:return []
    width=lambda s: face.getlength(s)
    if width(words)<=limit:return [words]
    # Prefer clause boundaries. Cut only when no complete clause will fit.
    rows=[]
    for _ in range(2):
        if width(words)<=limit:
            rows.append(words)
            break
        lo,hi=1,len(words)
        while lo+1<hi:
            mid=(lo+hi)//2
            if width(words[:mid])<=limit:lo=mid
            else:hi=mid
        if rows:
            while lo>1 and width(words[:lo]+'…')>limit:lo-=1
            rows.append(words[:lo].rstrip('，。！、：,. ')+'…')
            break
        cut=next((i for i in range(lo,max(0,lo//2),-1) if words[i-1] in '，。！、；？!?., '),lo)
        while cut>1 and words[cut:cut+1] in '，。！、；？!?.,':cut-=1
        rows.append(words[:cut].strip())
        words=words[cut:].lstrip()
    return rows

def render(text,box,offset,size):
    """Position by the physical game client rect, including non-primary/negative origins."""
    x0,y0,x1,y1=box
    w,h=x1-x0,y1-y0
    if w<480 or h<320:raise ValueError('窗口过小')
    scale=min(h/1080,w/1440)
    px=max(14,min(72,round(size*scale)))
    face=font(px)
    pad=round(px*.72)
    dot=round(px*.36)
    tail=round(px*1.4)
    limit=int(min(w*.68,px*27))-pad*2-tail
    rows=lines(text,face,max(px*6,limit))
    if not rows:raise ValueError('空字幕')
    step=round(px*1.40)
    width=int(max(face.getlength(s) for s in rows)+.99)+2*pad+tail
    height=step*len(rows)+round(px*.82)
    origin=(x0+(w-width)//2,y1-round(h*offset/100)-height)
    im=Image.new('RGBA',(width,height))
    p=ImageDraw.Draw(im)
    p.rounded_rectangle((0,0,width-1,height-1),radius=round(px*.68),fill=(8,20,35,225),
                        outline=(135,227,214,174),width=max(1,round(px/22)))
    mid=height//2
    for j,k in enumerate((.42,.88,.59)):
        x=pad+dot*j
        t=round(px*k/2)
        p.rounded_rectangle((x,mid-t,x+max(2,px//6),mid+t),radius=px//10,fill=(101,233,204,255))
    for i,s in enumerate(rows):
        a,b,c,d=face.getbbox(s)
        ypos=round(height/2+(i-(len(rows)-1)/2)*step-(d+b)/2)
        xpos=round((width+tail-(c+a))/2)
        p.text((xpos,ypos),s,fill=(247,251,255,255),font=face,stroke_width=max(1,px//24),stroke_fill=(3,9,20,235))
    return im,origin,rows


class _Header(C.Structure):
    _fields_=[('size',W.DWORD),('width',W.LONG),('height',W.LONG),('planes',W.WORD),
              ('bits',W.WORD),('unused',W.DWORD*6)]

class _Blend(C.Structure):
    _fields_=[('op',C.c_ubyte),('flags',C.c_ubyte),('alpha',C.c_ubyte),('format',C.c_ubyte)]

def _must(v):
    if not v:raise OSError('无法更新字幕浮窗')
    return v

class Layer:
    """A native layered STATIC popup with no mouse handling, activation or taskbar icon."""
    def __init__(self):
        u=self.u=C.WinDLL("user32",winmode=0x800)
        g=self.g=C.WinDLL("gdi32",winmode=0x800)
        p=C.c_void_p
        i=C.c_int
        self.old_dpi=None
        if hasattr(u,'SetThreadDpiAwarenessContext'):
            u.SetThreadDpiAwarenessContext.argtypes=[p]
            u.SetThreadDpiAwarenessContext.restype=p
            self.old_dpi=u.SetThreadDpiAwarenessContext(p(-4))
        u.CreateWindowExW.restype=p
        u.CreateWindowExW.argtypes=[W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,i,i,i,i,p,p,p,p]
        u.UpdateLayeredWindow.argtypes=[p,p,p,p,p,p,W.DWORD,p,W.DWORD]
        u.SetWindowPos.argtypes=[p,p,i,i,i,i,W.UINT]
        u.DestroyWindow.argtypes=[p]
        u.ShowWindow.argtypes=[p,i]
        u.PeekMessageW.argtypes=[p,p,W.UINT,W.UINT,W.UINT]
        u.TranslateMessage.argtypes=u.DispatchMessageW.argtypes=[p]
        g.CreateCompatibleDC.argtypes=[p]
        g.CreateDIBSection.argtypes=[p,p,W.UINT,p,p,W.DWORD]
        g.SelectObject.argtypes=[p,p]
        g.DeleteObject.argtypes=g.DeleteDC.argtypes=[p]
        g.CreateCompatibleDC.restype=g.CreateDIBSection.restype=g.SelectObject.restype=p
        # WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT.
        self.hwnd=_must(u.CreateWindowExW(0x080800A0,"STATIC","",0x80000000,
                                         0,0,1,1,None,None,None,None))
        self.visible=False

    def show(self,art,at):
        u,g=self.u,self.g
        w,h=art.size
        rect=_Header(C.sizeof(_Header),w,-h,1,32)
        ptr=C.c_void_p()
        dc=_must(g.CreateCompatibleDC(None))
        bitmap=previous=None
        try:
            bitmap=_must(g.CreateDIBSection(dc,C.byref(rect),0,C.byref(ptr),None,0))
            _must(ptr)
            previous=_must(g.SelectObject(dc,bitmap))
            rgba=art.convert('RGBa').tobytes('raw','BGRa')
            C.memmove(ptr,rgba,len(rgba))
            _must(u.UpdateLayeredWindow(self.hwnd,None,C.byref(W.POINT(*at)),C.byref(W.SIZE(w,h)),dc,
                                        C.byref(W.POINT(0,0)),0,C.byref(_Blend(0,0,255,1)),2))
            # HWND_TOPMOST, SWP_NOACTIVATE | SWP_SHOWWINDOW
            _must(u.SetWindowPos(self.hwnd,C.c_void_p(-1),*at,w,h,0x50))
            self.visible=True
        finally:
            if previous:g.SelectObject(dc,previous)
            if bitmap:g.DeleteObject(bitmap)
            g.DeleteDC(dc)

    def pump(self):
        msg=W.MSG()
        while self.u.PeekMessageW(C.byref(msg),self.hwnd,0,0,1):
            self.u.TranslateMessage(C.byref(msg))
            self.u.DispatchMessageW(C.byref(msg))

    def hide(self):
        if self.visible:
            self.u.ShowWindow(self.hwnd,0)
            self.visible=False

    def close(self):
        self.hide()
        if self.hwnd:self.u.DestroyWindow(self.hwnd)
        self.hwnd=None
        if self.old_dpi:self.u.SetThreadDpiAwarenessContext(self.old_dpi)

class Board:
    """Replace, never queue. Side screen state uses the same timer as the overlay."""
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.lock=threading.RLock()
        self.changed=threading.Event()
        self.item=None
        self.version=0
        self.visible=False
        self.error=False
        self.worker=None

    def publish(self,text,settings,expiry=None):
        with self.lock:
            self.version+=1
            now=self.clock()
            end=now+duration(text)
            if expiry is not None:end=min(end,expiry)
            self.item=(self.version,compact(text),settings['caption_height'],settings['caption_size'],end)
            self.visible=False
            self.changed.set()

    def clear(self):
        with self.lock:
            self.item=None
            self.visible=False
            self.changed.set()

    def current(self):
        with self.lock:
            if self.item and self.clock()>=self.item[4]:self.item=None
            return self.item

    def state(self):
        with self.lock:
            item=self.current()
            return dict(text=item[1] if item else '',visible=bool(item and self.visible),error=self.error,
                        left=max(0,int((item[4]-self.clock())*1000)) if item else 0,serial=self.version)

    def start(self,stop,target,layer=Layer):
        with self.lock:
            if self.worker and self.worker.is_alive():return
            self.worker=threading.Thread(target=self.loop,args=(stop,target,layer),daemon=True,name='coach-subtitles')
            self.worker.start()

    def loop(self,stop,target,make):
        window=last=None
        try:
            while not stop.is_set():
                self.changed.clear()
                item=self.current()
                try:
                    if item:
                        if not window:window=make()
                        game=target()
                    else:
                        game=None
                    if window:window.pump()
                    if item and game:
                        key=(item[0],game)
                        if key!=last:
                            art,at,_=render(item[1],game[2],item[2],item[3])
                            with self.lock:
                                if self.current()!=item or target()!=game:continue
                                window.show(art,at)
                                self.error=False
                                self.visible=True
                            last=key
                    else:
                        if window:window.hide()
                        self.visible=False
                        last=None
                except Exception:
                    self.error=True
                    self.visible=False
                    last=None
                    if window:window.close()
                    window=None
                    self.changed.wait(.5)
                self.changed.wait(.045 if item else .35)
        finally:
            if window:window.close()
            self.visible=False


class MonitorInfo(C.Structure):
    _fields_=[("size",W.DWORD),("screen",W.RECT),("work",W.RECT),("flags",W.DWORD)]


def desktop_target(foreground=False):
    """Only the monitor work area, never window titles, desktop pixels or game state."""
    if os.name!='nt':return None
    u=C.WinDLL('user32',use_last_error=True)
    rect=W.RECT()
    if foreground:
        u.GetForegroundWindow.restype=W.HWND
        u.MonitorFromWindow.argtypes=(W.HWND,W.DWORD)
        u.MonitorFromWindow.restype=W.HANDLE
        u.GetMonitorInfoW.argtypes=(W.HANDLE,C.POINTER(MonitorInfo))
        u.GetMonitorInfoW.restype=W.BOOL
        mon=u.MonitorFromWindow(u.GetForegroundWindow(),1)
        info=MonitorInfo()
        info.size=C.sizeof(info)
        if not mon or not u.GetMonitorInfoW(mon,C.byref(info)):return None
        rect=info.work
    else:
        if not u.SystemParametersInfoW(48,0,C.byref(rect),0):return None
    return ('desktop',0,(rect.left,rect.top,rect.right,rect.bottom))


def phrases(text,limit=34):
    words=compact(text)
    out=[]
    while len(words)>limit:
        cut=next((i for i in range(limit,limit//2,-1) if words[i-1] in '。，、；：？！,.:;!? '),limit)
        out.append(words[:cut].strip())
        words=words[cut:].strip()
    if words:out.append(words)
    return out


class LoungeBoard(Board):
    """A separate short-lived, click-through caption stream for an explicitly opened chat."""
    def __init__(self,clock=time.monotonic):
        super().__init__(clock)
        self.pending=[]
        self.owner=""

    def publish_chat(self,job,text,settings,voiced=False):
        parts=phrases(text)
        with self.lock:
            self.clear()
            if not parts:return
            self.owner=job
            at=self.clock()
            for part in parts:
                self.version+=1
                speed=max(.8,min(1.25,settings.get("speed_factor",1))) if voiced else 1
                at+=max(2.5,min(9.,len(part)*(.205 if voiced else .17)/speed+.52))
                self.pending.append((self.version,part,settings.get("caption_height",16),settings.get("caption_size",24),at))
            self.item=self.pending.pop(0)
            self.changed.set()

    def current(self):
        with self.lock:
            while self.item and self.clock()>=self.item[4]:
                self.item=self.pending.pop(0) if self.pending else None
                self.visible=False
            return self.item

    def clear(self,job=None):
        with self.lock:
            if job is not None and job!=self.owner:return
            self.pending.clear()
            self.owner=""
            super().clear()
