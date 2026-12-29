"""Windows Core Audio rendering to ONE chosen endpoint, including alerts.

No numeric waveOut indexes, friendly-name matching, or device-mapper fallback.
A default route is opt-in and resolves once per utterance. A disconnected pin
must never send output to a different device, including cached or hotkey audio.
"""
from __future__ import annotations
from contextlib import contextmanager
import ctypes as C
import hashlib
import re
import sys
import threading
import time
import uuid

NONE = 'unselected'
DEFAULT = 'default'
P, U, L = C.c_void_p, C.c_uint32, C.c_int64
B = C.byref
NOT_READY = '输出设备不可用，已停播。请连接原设备或重新选择'
CHOOSE = '请先在语音设置中选择输出设备'

class DeviceError(OSError):
    pass

def valid(value):
    return isinstance(value, str) and (value in (NONE, DEFAULT) or bool(re.fullmatch('ep-[0-9a-f]{64}',value)))

def fingerprint(device_id):
    return 'ep-' + hashlib.sha256(device_id.encode('utf8')).hexdigest()

class Guid(C.Structure):
    _fields_=[('a',U),('b',C.c_uint16),('c',C.c_uint16),('d',C.c_ubyte*8)]
    @classmethod
    def make(cls, s):
        return cls.from_buffer_copy(uuid.UUID(s).bytes_le)

class _Key(C.Structure):
    _fields_=[('id',Guid),('pid',U)]

class _Variant(C.Structure):
    _fields_=[('type',C.c_uint16),('padding',C.c_uint16*3),('value',P),('rest',P*2)]

class _Format(C.Structure):
    _pack_=1
    _fields_=[('format',C.c_uint16),('channels',C.c_uint16),('rate',U),('avg',U),
              ('align',C.c_uint16),('bits',C.c_uint16),('size',C.c_uint16)]

_ENUM=Guid.make('BCDE0395-E52F-467C-8E3D-C4579291692E')
_IENUM=Guid.make('A95664D2-9614-4F35-A746-DE8DB63617E6')
_IAUDIO=Guid.make('1CB9AD4C-DBFA-4C32-B178-C2F568A703B2')
_IRENDER=Guid.make('F294ACFC-3146-4483-A7BF-ADDCA7C260E2')
_FRIENDLY=_Key(Guid.make('A45C254E-DF1C-4EFD-8020-67D146A850E0'),14)

def _check(hr):
    if hr < 0:
        raise DeviceError(NOT_READY)

def _method(ptr,n,*types):
    if not ptr:raise DeviceError(NOT_READY)
    address=C.cast(ptr,C.POINTER(C.POINTER(P))).contents[n]
    return C.WINFUNCTYPE(C.c_int32,P,*types)(address)

def _call(ptr,n,types,*args):
    _check(_method(ptr,n,*types)(ptr,*args))

def _release(ptr):
    if ptr:
        _method(ptr,2)(ptr)
        ptr.value=None

@contextmanager
def _com():
    if sys.platform!='win32':
        raise DeviceError('本版副屏播放需要 Windows')
    ole=C.WinDLL('ole32',winmode=0x800)
    ole.CoInitializeEx.argtypes=[P,U]
    ole.CoCreateInstance.argtypes=[P,P,U,P,P]
    ole.CoUninitialize.restype=ole.CoTaskMemFree.restype=None
    ole.CoTaskMemFree.argtypes=ole.PropVariantClear.argtypes=[P]
    hr=ole.CoInitializeEx(None,0)
    if hr & 0xffffffff != 0x80010106: # existing STA also supports these interfaces
        _check(hr)
    enumerator=P()
    try:
        _check(ole.CoCreateInstance(B(_ENUM),None,23,B(_IENUM),B(enumerator)))
        yield ole,enumerator
    finally:
        _release(enumerator)
        if hr>=0:ole.CoUninitialize()

def _key(ole,dev):
    address=P()
    _call(dev,5,(P,),B(address))
    try:
        if not address:raise DeviceError(NOT_READY)
        return fingerprint(C.wstring_at(address))
    finally:
        ole.CoTaskMemFree(address)

def _title(ole,dev):
    props=P()
    v=_Variant()
    try:
        _call(dev,4,(U,P),0,B(props))
        _call(props,5,(P,P),B(_FRIENDLY),B(v))
        if v.type==31 and v.value:
            title=' '.join(C.wstring_at(v.value).split())[:200]
            if title:return title
    except DeviceError:
        pass
    finally:
        ole.PropVariantClear(B(v))
        _release(props)
    return 'Windows 音频设备'

def _devices(ole,enum,wanted=None):
    """For binding, return only the matching live render endpoint; never try a substitute."""
    default=P()
    default_key=''
    if wanted is None:
        try:
            _call(enum,4,(U,U,P),0,1,B(default))
            default_key=_key(ole,default)
        except DeviceError:
            pass
        finally:
            _release(default)
    items=[]
    collection=P()
    try:
        _call(enum,3,(U,U,P),0,1,B(collection))
        count=U()
        _call(collection,3,(P,),B(count))
        for i in range(count.value):
            dev=P()
            try:
                _call(collection,4,(U,P),i,B(dev))
                key=_key(ole,dev)
                if wanted is not None:
                    if key==wanted:
                        owned=dev
                        dev=P()
                        return owned
                else:
                    items.append(dict(key=key,name=_title(ole,dev)))
            except DeviceError:
                continue
            finally:
                _release(dev)
    finally:
        _release(collection)
    if wanted is not None:raise DeviceError(NOT_READY)
    return dict(devices=items,default=default_key)

def inventory():
    with _com() as (ole,enum):
        return _devices(ole,enum)

def describe(info,selected):
    pin=info['default'] if selected==DEFAULT else selected
    name=next((d['name'] for d in info['devices'] if d['key']==pin),'')
    return dict(ready=bool(name),name=name,pin=pin,
                message=('跟随系统 · ' if selected==DEFAULT else '已锁定 · ')+name if name else
                        CHOOSE if selected==NONE else NOT_READY)

class VolumeStream:
    """Apply only this coach's gain, after caching/recording. Never touch a Windows mixer."""
    def __init__(self,inner,rate,volume):
        self.inner=inner
        self.volume=volume
        self.ramp=max(1,rate//250)
        self.max_block=min(getattr(inner,"max_block",1<<30),max(2,(rate//25)*2))
        self.last=None

    def write(self,block):
        from array import array
        if len(block)%2:raise DeviceError("声音数据损坏")
        target=self.volume()
        if type(target) is not int or not 0<=target<=100:target=0
        previous,self.last=self.last,target
        if target==0:return self.inner.write(bytes(len(block)))
        if target==100 and previous in (100,None):return self.inner.write(block)
        samples=array("h")
        samples.frombytes(block)
        smooth=min(len(samples),self.ramp) if previous not in (None,target) else 0
        for i in range(smooth):
            level=previous+(target-previous)*(i+1)/smooth
            samples[i]=round(samples[i]*level/100)
        if target!=100:
            for i in range(smooth,len(samples)):samples[i]=round(samples[i]*target/100)
        return self.inner.write(samples.tobytes())

    def busy(self):return self.inner.busy()
    def close(self,now=False):return self.inner.close(now=now)


class Outputs:
    def __init__(self, scan=inventory, render=None, volume=None):
        self.volume=volume
        self.scan=scan
        self.render=render or Stream
        self.lock=threading.Lock()
        self.next_scan=0.
        self.info={'devices':[],'default':''}

    def current(self,selected,force=False):
        with self.lock:
            if force or time.monotonic()>=self.next_scan:
                try:
                    self.info=self.scan()
                except OSError:
                    self.info=dict(devices=[],default='')
                self.next_scan=time.monotonic()+2.
            return {**self.info,**describe(self.info,selected)}

    def bind(self,selected,stop):
        """Preflight before synthesis. The Stream re-opens that exact endpoint afterwards."""
        if not valid(selected) or selected==NONE:raise DeviceError(CHOOSE)
        state=self.current(selected,True)
        if not state['ready']:raise DeviceError(NOT_READY)
        pin=state['pin']
        def sink(rate):
            if stop():raise DeviceError('已停止')
            out=self.render(rate,pin,stop)
            return VolumeStream(out,rate,self.volume) if self.volume else out
        return sink

    def alert(self,selected,stop,freq,ms):
        # No winsound.Beep: that would bypass a fixed endpoint.
        from math import sin,pi
        from array import array
        rate=16000
        count=int(rate*ms/1000)
        try:
            factory=self.bind(selected,stop)
            pcm=array('h',(int(3000*min(1,i/64,(count-i)/64)*sin(i*2*pi*freq/rate))
                         for i in range(count))).tobytes()
            out=factory(rate)
            try:
                out.write(pcm)
                while not stop() and out.busy():
                    time.sleep(.006)
            finally:
                out.close(now=stop())
        except OSError:
            pass

class Stream:
    """Shared WASAPI PCM on a specific IMMDevice. Construct, write and close on one thread."""
    def __init__(self,rate,key,stop):
        if not valid(key) or key in (DEFAULT,NONE) or not 8000<=rate<=192000:
            raise DeviceError(NOT_READY)
        self.stop=stop
        self.client,self.render,self.dev=P(),P(),P()
        self.ctx=_com()
        self.started=False
        self.capacity=U()
        self.max_block=max(2,int(rate*.04)*2)
        self.deadline=0.
        ole,enum=self.ctx.__enter__()
        try:
            self.dev=_devices(ole,enum,key)
            _call(self.dev,3,(P,U,P,P),B(_IAUDIO),23,None,B(self.client))
            fmt=_Format(1,1,rate,rate*2,2,16,0)
            # AUTOCONVERTPCM | SRC_DEFAULT_QUALITY | NOPERSIST. No stream migration.
            _call(self.client,3,(U,U,L,L,P,P),0,0x88080000,1200000,0,B(fmt),None)
            _call(self.client,4,(P,),B(self.capacity))
            _call(self.client,14,(P,P),B(_IRENDER),B(self.render))
            if not self.capacity.value:raise DeviceError(NOT_READY)
        except BaseException:
            self.close(now=True)
            raise

    def _padding(self):
        pad=U()
        _call(self.client,6,(P,),B(pad))
        return pad.value

    def write(self,block):
        if len(block)%2:raise DeviceError('声音数据损坏，已停止')
        offset=0
        until=time.monotonic()+2.
        while offset<len(block):
            if self.stop():raise DeviceError('已停止')
            count=min(self.capacity.value-self._padding(), (len(block)-offset)//2)
            if count<=0:
                if time.monotonic()>until:raise DeviceError(NOT_READY)
                time.sleep(.005)
                continue
            address=P()
            _call(self.render,3,(U,P),count,B(address))
            flags=2
            try:
                if not address:raise DeviceError(NOT_READY)
                C.memmove(address,block[offset:offset+count*2],count*2)
                if self.stop():raise DeviceError('已停止')
                flags=0
            finally:
                _call(self.render,4,(U,U),count,flags)
            if not self.started:
                if self.stop():raise DeviceError('已停止')
                _call(self.client,10,())
                self.started=True
            offset+=count*2
            until=self.deadline=time.monotonic()+2.

    def busy(self):
        if not self.started or not self._padding():return False
        if time.monotonic()>self.deadline:raise DeviceError(NOT_READY)
        return True

    def close(self,now=False):
        if not self.ctx:return
        try:
            if self.started:
                try:
                    _call(self.client,11,())
                    if now:_call(self.client,12,())
                except DeviceError:
                    pass
        finally:
            for ptr in (self.render,self.client,self.dev):
                _release(ptr)
            self.ctx.__exit__(None,None,None)
            self.ctx=None
