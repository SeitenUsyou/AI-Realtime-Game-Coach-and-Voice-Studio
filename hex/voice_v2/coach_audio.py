"""副屏专用的短句 PCM 缓存。只存在内存中，不向模型发送缓存内容。"""
from __future__ import annotations
from collections import OrderedDict
import time
import threading
import json
from pathlib import Path
if __package__:
    from . import session_player as player
else:
    import session_player as player


class ShortAudio:
    def __init__(self, limit=12*1024*1024, max_seconds=8, max_age=1800):
        self.clips=OrderedDict()
        self.limit=limit
        self.size=0
        self.seconds=max_seconds
        self.age=max_age
        self.hits=0
        self.lock=threading.Lock()
        self.generation=0

    def clear(self):
        with self.lock:
            self.size=0
            self.generation+=1
            self.clips.clear()

    @staticmethod
    def key(request):
        files=[]
        for field in ("spk_audio_prompt","emo_audio_prompt"):
            if field in request:
                try:
                    st=Path(request[field]).stat()
                    files.append((st.st_size,st.st_mtime_ns))
                except OSError:
                    return None
        return json.dumps(request,ensure_ascii=False,sort_keys=True),tuple(files)

    def speak(self,server,request,should_stop,on_start,sink=None,stream=None,allow=True):
        sink=sink or player.WaveOut
        stream=stream or player.speak
        key=self.key(request) if allow and len(request["text"])<=160 else None
        with self.lock:
            generation=self.generation
            clip=self.clips.get(key)
            if clip:
                if time.perf_counter()-clip[0]>=self.age:
                    self.size-=len(self.clips.pop(key)[2])
                    clip=None
                else:
                    self.clips.move_to_end(key)
                    self.hits+=1
        if clip:
            return play_clip(clip[1],clip[2],should_stop,on_start,sink)

        data=bytearray()
        cap=0
        rate=0
        class Record:
            def __init__(self,hz):
                nonlocal cap,rate
                self.out=sink(hz)
                self.max_block=getattr(self.out, 'max_block', 1 << 30)
                rate=hz
                cap=min(self_limit, int(hz*2*self_seconds)) if key else 0
            def write(self,block):
                nonlocal cap
                self.out.write(block)
                if cap and len(data)+len(block)<=cap:
                    data.extend(block)
                elif cap:
                    data.clear()
                    cap=0
            def busy(self):
                return self.out.busy()
            def close(self,now=False):
                self.out.close(now=now)
        self_limit,self_seconds=self.limit,self.seconds
        result=stream(server,request,should_stop=should_stop,sink=Record,on_start=on_start,timeout=12)
        if data and key and result["ok"] and not result["stopped"] and not should_stop():
            with self.lock:
                if generation==self.generation:
                    if key in self.clips:self.size-=len(self.clips.pop(key)[2])
                    self.clips[key]=(time.perf_counter(),rate,bytes(data))
                    self.size+=len(data)
                    while self.size>self.limit or len(self.clips)>96:
                        self.size-=len(self.clips.popitem(last=False)[1][2])
        return dict(result,cached=False)


def play_clip(rate,pcm,should_stop,on_start,sink):
    t0=time.perf_counter()
    result=dict(cached=True,ok=False,stopped=False,first_ms=0,seconds=0.,gap=0.,error="")
    sound=None
    try:
        if not should_stop():
            sound=sink(rate)
            n=min(max(2,int(rate*.10)*2),getattr(sound,'max_block',1<<30))
            for i in range(0,len(pcm),n):
                if should_stop():break
                block=pcm[i:i+n]
                sound.write(block)
                result["seconds"]+=len(block)/(2*rate)
                if i==0:
                    result["first_ms"]=max(1,round((time.perf_counter()-t0)*1000))
                    if on_start:on_start(result["first_ms"])
            player._wait(sound,should_stop)
        result["stopped"]=bool(should_stop())
        result["ok"]=bool(result["first_ms"])
    except Exception as e:
        result["error"]=str(e)
    finally:
        if sound is not None:
            sound.close(now=result["stopped"] or not result["ok"])
    return result
