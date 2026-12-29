"""One explicit, in-memory cloud session. Fixed HTTPS providers, no uploads or retries."""
from __future__ import annotations
import base64
import json
import queue
import re
import threading
import time
import os
import requests

MODELS={'speech-2.8-turbo':'MiniMax Turbo','speech-2.8-hd':'MiniMax HD',
        'cosyvoice-v3.5-flash':'CosyVoice 3.5 Flash'}
VOICES={'danya_xuejie':'淡雅学姐','Chinese (Mandarin)_Warm_Bestie':'温暖闺蜜',
        'qiaopi_mengmei':'俏皮萌妹','tianxin_xiaoling':'甜心小玲',
        'Chinese (Mandarin)_Soft_Girl':'柔和少女','Chinese (Mandarin)_Sweet_Lady':'甜美女声',
        'Chinese (Mandarin)_Crisp_Girl':'清脆少女','Chinese (Mandarin)_Gentle_Senior':'温柔学姐',
        'female-yujie':'御姐音色','female-shaonv':'少女音色','female-chengshu':'成熟女性音色',
        'custom':'我的音色 · 选择账号音色或复刻'}
RATE=24000
MAX_BYTES=RATE*2*75

class CloudError(Exception):
    """Public, fixed text only. Never include service bodies, URLs or credentials."""

def unsafe(text):
    # Prefer the local fallback if a line looks like an identifier or contains markup.
    return (not text.strip() or len(text)>200 or
            bool(re.search(r'(?:https?://|www\.|[<>\\@#]|[a-z]:/|(?:sk|key|api)[_-]\w+|'
                           r'\bBearer\s|[A-Za-z0-9_=-]{24,}|\d{7}|(?:\d{1,3}\.){3}\d|'
                           r'密码|密钥|验证码|令牌|召唤师名|玩家ID)',text,re.I)))

class Account:
    def __init__(self,cfg,key,voice,space):
        self.model=cfg['cloud_model']
        self.ali=self.model=='cosyvoice-v3.5-flash'
        self.preset=cfg['cloud_voice']
        self.key=(key or os.getenv('DASHSCOPE_API_KEY' if self.ali else 'MINIMAX_API_KEY','')).strip()
        if not re.fullmatch(r'[A-Za-z0-9_.~+/=-]{12,1536}',self.key):
            raise CloudError('请填写对应平台的 API Key，或使用本机已有的环境变量')
        custom=self.ali or self.preset=='custom'
        self.voice=voice.strip() if custom else self.preset
        if custom and not re.fullmatch(r'[A-Za-z0-9_.-]{2,128}' if self.ali else r'[A-Za-z0-9()_. -]{2,256}',self.voice):
            raise CloudError('请填写与这个模型匹配的音色 ID')
        self.space=space.strip()
        if self.ali and not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,61}[a-z0-9]',self.space):
            raise CloudError('请填写百炼北京业务空间 ID，不要填写网址')
        self.label=MODELS[self.model]+' · '+('自定义音色' if custom else VOICES[self.preset])
        self.disabled=threading.Event()

    def request(self,text,speed):
        if self.disabled.is_set() or unsafe(text):
            raise CloudError('此句仅显示字幕')
        head={'Authorization':'Bearer '+self.key,'Accept':'text/event-stream','Content-Type':'application/json'}
        if self.ali:
            url='https://'+self.space+'.cn-beijing.maas.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer'
            head['X-DashScope-SSE']='enable'
            body={'model':self.model,'input':dict(text=text,voice=self.voice,format='pcm',sample_rate=RATE,rate=speed)}
        else:
            url='https://api.minimax.cn/v1/t2a_v2'
            body=dict(model=self.model,text=text,stream=True,stream_options={'exclude_aggregated_audio':True},
                    voice_setting=dict(voice_id=self.voice,speed=speed,vol=1,pitch=0),
                    audio_setting=dict(sample_rate=RATE,format='pcm',channel=1),output_format='hex')
        return url,head,body

class Session:
    def __init__(self):
        self.lock=threading.RLock()
        self.account=None
        self.reason=''
        self.until=0.0

    def reset(self):
        with self.lock:
            if self.account:
                self.account.disabled.set()
                self.account=None
            self.reason=''
            self.until=0.0

    def enable(self,account):
        with self.lock:
            self.reset()
            self.account=account

    def get(self):
        with self.lock:
            if not self.account:
                return None,self.reason or '未授权本次云端合成'
            if time.monotonic()<self.until:
                return None,self.reason
            return self.account,''

    def fail(self,acct,message):
        denied = None
        with self.lock:
            if self.account is not acct:return
            if '401' in message or '403' in message or '拒绝' in message:
                self.reset()
                denied = getattr(acct, "on_denied", None)
                self.reason='云端拒绝本次请求，请核对密钥、音色与余额后重新启用'
            else:
                self.reason='云端暂不可用，30 秒内仅显示字幕'
                self.until=time.monotonic()+30
        if denied:
            denied()

def events(response,ali,stop,meter=None):
    count=total=0
    for line in response.iter_lines(chunk_size=4096):
        if stop.is_set():
            return
        if not line or line.startswith((b'event:', b'id:', b':',b'retry:')):
            continue
        if line.startswith(b'data:'):line=line[5:].strip()
        if not line or line==b'[DONE]': break
        count+=len(line)
        if count>MAX_BYTES*4+1048576:raise CloudError('云端回复超过短句限制')
        obj=json.loads(line)
        if ali:
            if obj.get('code'):raise CloudError('百炼拒绝合成')
            output=obj['output']
            finished=output.get('finish_reason')=='stop'
            audio=(output.get('audio') or {}).get('data') or ''
            # The final object can contain a URL. Never follow it or replay a whole clip.
            raw=base64.b64decode(audio,validate=True) if audio and (not finished or not total or output.get('type')=='sentence-synthesis') else b''
        else:
            if (obj.get('base_resp') or {}).get('status_code',0)!=0:raise CloudError('MiniMax 拒绝合成')
            data=obj['data']
            if data.get('status') not in (1,2):raise CloudError('云端响应状态异常')
            finished=data['status']==2
            audio=data.get('audio') or ''
            raw=bytes.fromhex(audio) if audio and (not finished or not total) else b''
        if finished and meter is not None:
            # Cumulative usage belongs to the terminal packet, never to each audio chunk.
            meter.complete(obj)
        if raw:
            if not total and raw.startswith((b'RIFF',b'ID3',b'OggS',b'fLaC')):
                raise CloudError('云端未按约定返回 PCM')
            total+=len(raw)
            if total>MAX_BYTES:raise CloudError('云端音频超过短句限制')
            yield raw
        if finished:
            if not total or total%2:raise CloudError('云端音频为空或不完整')
            return
    if not stop.is_set():raise CloudError('云端音频未完整返回')

def receive(account,request,timeout,inbox,stop,*,meter=None):
    """Only produces PCM into the single player's private queue. No device in this thread."""
    def put(x):
        while not stop.is_set() and not account.disabled.is_set():
            try:
                inbox.put(x,timeout=.04)
                return True
            except queue.Full: pass
        return False
    try:
        url,head,body=account.request(*request)
        with requests.Session() as client:
            client.trust_env=False
            if stop.is_set() or account.disabled.is_set(): return
            if meter is not None:meter.sent()
            if stop.is_set() or account.disabled.is_set():return
            with client.post(url,headers=head,json=body,stream=True,timeout=(min(timeout,2),timeout),
                             allow_redirects=False) as response:
                if response.status_code!=200:raise CloudError('云端 HTTP '+str(response.status_code))
                if not put(RATE):return
                carry=bytearray()
                audible=False
                for raw in events(response,account.ali,stop,meter):
                    if stop.is_set() or account.disabled.is_set():return
                    if not audible:
                        carry.extend(raw)
                        if not raw.strip(b'\0'):continue
                        audible=True
                        if meter is not None:meter.mark()
                        raw=bytes(carry)
                    if not put(raw):return
                if not audible:raise CloudError('云端返回静音')
                put(b'')
    except CloudError as e:
        put(e)
    except Exception:
        # Requests exceptions may include identifiers and vendor response fields.
        put(CloudError('云端连接失败或音频格式不符'))
