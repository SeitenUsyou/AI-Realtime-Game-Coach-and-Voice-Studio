"""Lightweight snapshot of memory headroom. No process enumeration or OS changes."""
from __future__ import annotations
import ctypes as C
import os
from ctypes import wintypes as W

# Conservative admission policy for a *new* IndexTTS worker, not a model size claim.
MIN_COMMIT_MIB = 8192
MIN_RAM_MIB = 4096
TIGHT_COMMIT_MIB = 2048


class Performance(C.Structure):
    _fields_ = [('cb',W.DWORD)] + [(k,C.c_size_t) for k in (
        'CommitTotal','CommitLimit','CommitPeak','PhysicalTotal','PhysicalAvailable',
        'SystemCache','KernelTotal','KernelPaged','KernelNonpaged','PageSize')] + [
        (k,W.DWORD) for k in ('HandleCount','ProcessCount','ThreadCount')]


def measure():
    if os.name!='nt':
        return None
    try:
        call=C.WinDLL('psapi', use_last_error=True).GetPerformanceInfo
        call.argtypes=[C.POINTER(Performance),W.DWORD]
        call.restype=W.BOOL
        p=Performance()
        if not call(C.byref(p),C.sizeof(p)) or not p.PageSize or not p.CommitLimit or not p.PhysicalTotal:
            return None
        mb=lambda pages: max(0,int(pages))*p.PageSize//(1024*1024)
        return {'commit_free':mb(p.CommitLimit-p.CommitTotal),'ram_free':mb(p.PhysicalAvailable)}
    except (AttributeError,ValueError,OSError):
        return None


def headroom():
    data = measure()
    if data is None:
        return {'known':False,'pause':False,'critical':False,'message':'暂时无法读取系统内存余量'}
    c,r=data['commit_free'],data['ram_free']
    pause=c<MIN_COMMIT_MIB or r<MIN_RAM_MIB
    message=f'可用内存 {r/1024:.1f} GiB · 提交余量 {c/1024:.1f} GiB'
    if pause:
        message+='。暂缓新加载 IndexTTS，可先使用字幕，释放内存后再点「启动引擎」。'
    return dict(data,known=True,pause=pause,critical=c<TIGHT_COMMIT_MIB,message=message)
