"""Explicit, one-shot MiniMax voice lookup and clone preview.
No automatic calls, file paths, account cache, retries, or implicit activation.
"""
from __future__ import annotations
import hashlib
import io
import json
import os
import re
import struct
import threading
import time
import wave
from urllib.parse import urlsplit

import requests
from cloud_speech import CloudError

BASE='https://api.minimax.cn/v1/'
MAX_BYTES=24000*2*300+44
SAMPLE='先别追，等队友。没关系，下波我们一起打。'
GROUPS={'system':'system_voice','voice_cloning':'voice_cloning','voice_generation':'voice_generation'}
MODELS={'speech-2.8-turbo','speech-2.8-hd'}
FEE="首次正式合成可能额外收取 9.90 元音色费"
NOT_AUTH='请在局外重新确认本次操作'
CANCELLED='设置或对局状态已变化，已中止后续操作。若已提交请先核对平台记录'

def _secret(key):
    if not isinstance(key,str):raise CloudError('请检查密钥')
    secret=(key or os.getenv('MINIMAX_API_KEY','')).strip()
    if not re.fullmatch(r'[A-Za-z0-9_.~+/=-]{12,1536}',secret):
        raise CloudError('请填写中国内地开放平台 API Key，或配置 MINIMAX_API_KEY')
    return secret

def voice_id(value):
    return isinstance(value,str) and bool(re.fullmatch('[A-Za-z][A-Za-z0-9_-]{6,254}[A-Za-z0-9]',value))

def parse_sample(wav):
    """Only a canonical mono 24 kHz PCM from the inspector. No tags or original filename."""
    if not isinstance(wav,bytes) or not 44+24000*20<=len(wav)<=MAX_BYTES:
        raise CloudError('请选择 10 秒至 5 分钟的干声')
    header=struct.pack('<4sI4s4sIHHIIHH4sI',b'RIFF',len(wav)-8,b'WAVE',b'fmt ',16,1,1,24000,48000,2,16,b'data',len(wav)-44)
    if wav[:44]!=header or len(wav)%2:
        raise CloudError('请重新在本机检查干声')
    # audioop is still available on the local 3.11, but avoid depending on a deprecated module.
    import numpy as np
    raw=np.frombuffer(wav,dtype='<i2',offset=44).astype('float32')
    if np.abs(raw).max()<320 or np.mean(raw*raw)<60**2:raise CloudError('录音过轻或接近静音')
    if np.mean(np.abs(raw)>32700)>.01:raise CloudError('削波严重，请换没有爆音的干声')
    return len(raw)/24000

def decode_body(raw):
    if len(raw)<4:raise CloudError('无效请求')
    length=int.from_bytes(raw[:4],'little')
    if length>4096 or len(raw)>MAX_BYTES+4100:raise CloudError('请求过长')
    try:data=json.loads(raw[4:4+length])
    except (ValueError,TypeError):raise CloudError('设置异常') from None
    if not isinstance(data,dict):raise CloudError('无效设置')
    return data,raw[4+length:]

def _body(response,limit):
    if response.status_code!=200:
        raise CloudError('平台请求失败 · HTTP '+str(response.status_code))
    payload=bytearray()
    for part in response.iter_content(32768):
        payload.extend(part)
        if len(payload)>limit:raise CloudError('平台返回过长，未继续')
    return bytes(payload)

def _post(session,endpoint,key,**kwargs):
    assert endpoint in ('files/upload','voice_clone','get_voice')
    with session.post(BASE+endpoint,headers={'Authorization':'Bearer '+key},stream=True,
                      allow_redirects=False,timeout=(4,60),**kwargs) as response:
        data=json.loads(_body(response,2097152))
    base=data.get('base_resp') or {}
    code=base.get('status_code')
    if type(code)!=int or code!=0:
        public_code=str(code) if type(code)==int else '未知'
        raise CloudError('平台未确认成功 · 代码 '+public_code+'。请先查平台记录，避免重复提交')
    return data

def catalogue(data):
    group=data.get('group')
    cursor=data.get('cursor','')
    if (group not in GROUPS or not isinstance(cursor,str) or len(cursor)>512 or data.get('read') is not True):
        raise CloudError(NOT_AUTH)
    payload=dict(voice_type=group,page_size=100)
    if cursor:payload['cursor']=cursor
    with requests.Session() as session:
        session.trust_env=False
        result=_post(session,'get_voice',_secret(data.get("key","")),json=payload)
    rows=[]
    for item in (result.get(GROUPS[group]) or [])[:100]:
        param=item.get('voice_id','')
        if isinstance(param,str) and re.fullmatch(r'[A-Za-z0-9()_. -]{2,256}',param):
            title=' '.join(str(item.get('voice_name') or item.get('name') or '').split())[:80]
            rows.append([param,title or param])
    cursor=result.get('next_cursor') or ''
    if not isinstance(cursor,str) or len(cursor)>512:cursor=''
    return dict(ok=True,items=rows,cursor=cursor)

def _demo(session,url):
    # Fetch ONLY the documented preview CDN. Do not send the API key; no redirects or cookies.
    parts=urlsplit(url)
    if (parts.scheme!='https' or parts.netloc!='filecdn.minimax.chat' or not parts.path.startswith('/public/')
            or parts.fragment or '..' in parts.path or len(url)>3072):raise CloudError('试听链接无法验证')
    session.cookies.clear()
    with session.get(url,timeout=(4,12),allow_redirects=False,stream=True) as response:
        raw=_body(response,3*1024*1024)
    import soundfile as sf
    import numpy as np
    with sf.SoundFile(io.BytesIO(raw)) as f:
        if not 8000<=f.samplerate<=48000 or f.channels not in (1,2) or f.format not in ('MP3','WAV','MPEG'):
            raise CloudError('试听格式不支持')
        samples=f.read(f.samplerate*25+1,dtype='int16',always_2d=True)
        if not len(samples) or len(samples)>f.samplerate*25:raise CloudError('试听长度异常')
        pcm=np.rint(samples.mean(axis=1)).astype('<i2').tobytes()
        if not pcm.strip(b'\0'):raise CloudError('试听无声')
        return f.samplerate,pcm

class Workshop:
    def __init__(self):
        self.lock=threading.Lock()
        self.busy=threading.Lock()
        self.cache=None
        self.generation=0
        self.used=set()

    def reset(self):
        with self.lock:
            self.cache=None
            self.generation+=1

    def expire(self):
        with self.lock:
            if self.cache and time.monotonic()>=self.cache[0]:self.cache=None

    def sample(self):
        with self.lock:
            if self.cache and time.monotonic()<self.cache[0]:return self.cache[1:]
            self.cache=None
        raise CloudError('请先完成复刻试听，或试听缓存已过期')

    def create(self,data,wav,current):
        name=data.get('voice')
        model=data.get('model')
        if not voice_id(name):raise CloudError('音色 ID 需 8–256 位，以字母开头，字母或数字结尾，中间可含 - 或 _')
        if model not in MODELS or data.get('rights') is not True or data.get('cost') is not True:
            raise CloudError(NOT_AUTH)
        parse_sample(wav)
        if hashlib.sha256(wav).hexdigest()!=data.get('digest'):raise CloudError('文件已更换，请重新确认')
        secret=_secret(data.get('key',''))
        if not self.busy.acquire(False):raise CloudError('上次提交尚未返回，请勿重复点击')
        try:
            if not current():raise CloudError(CANCELLED)
            with self.lock:
                if name in self.used:raise CloudError('本次已提交过该音色 ID，请先在平台核对结果')
                self.used.add(name)
                self.cache=None
                ticket=self.generation
            with requests.Session() as session:
                session.trust_env=False
                result=_post(session,'files/upload',secret,data={'purpose':'voice_clone'},
                             files={'file':('reference.wav',wav,'audio/wav')})
                fileid=result['file']['file_id']
                if not re.fullmatch(r'[1-9][0-9]{0,24}',str(fileid)):raise CloudError('上传未确认，未请求复刻')
                if not current() or ticket!=self.generation:raise CloudError(CANCELLED)
                meter=data.get("_meter")
                if meter is not None:meter.sent()
                result=_post(session,'voice_clone',secret,json=dict(file_id=int(fileid),voice_id=name,text=SAMPLE,model=model))
                if result.get('input_sensitive'):raise CloudError('平台未通过音频检查。请核对使用授权')
                if meter is not None:meter.complete(result)
                if not current() or ticket!=self.generation:raise CloudError(CANCELLED)
                try:
                    hz,pcm=_demo(session,result['demo_audio'])
                except Exception:
                    return dict(ok=True,voice=name,playable=False,message='复刻请求已成功，但试听文件未取得。保留音色 ID，勿重复上传。')
                with self.lock:
                    if ticket!=self.generation:raise CloudError(CANCELLED)
                    self.cache=(time.monotonic()+600,hz,pcm)
                return dict(ok=True,voice=name,playable=True,message='复刻已返回，尚未启用正式合成。可重听 10 分钟内的试听缓存。')
        finally:self.busy.release()
