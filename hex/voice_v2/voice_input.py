"""One explicit transcription. The client owns the mic; this module receives a short WAV."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import threading
import time
import requests

EXE=Path(__file__).with_name('CoachDictation.exe')
def verified_helper():
    try:
        digest=EXE.with_suffix(".sha256").read_text("ascii").strip()
        return bool(not EXE.is_symlink() and EXE.is_file() and re.fullmatch(r"[0-9a-f]{64}",digest) and
                    hashlib.sha256(EXE.read_bytes()).hexdigest()==digest)
    except (OSError,UnicodeError):
        return False

MODEL='qwen-audio-3.1-asr-flash'
MAX=30*32000+44
TERMS={w:3 for w in '英雄联盟 峡谷 双排 排位 打野 中单 上单 下路 辅助 大龙 小龙 纳什男爵 补刀 团战 海克斯 闪现 技能冷却 ADC AP AD CD LOL'.split()}
LOCK=threading.Lock()

class InputError(Exception):pass

def check(wav,*,offline=False):
    if not isinstance(wav,bytes) or not (44+11200<=len(wav)<=MAX) or len(wav)%2:
        raise InputError("录音需要 0.35 至 30 秒")
    ref=struct.pack('<4sI4s4sIHHIIHH4sI',b'RIFF',len(wav)-8,b'WAVE',b'fmt ',16,1,1,16000,32000,2,16,b'data',len(wav)-44)
    if wav[:44]!=ref:raise InputError("请使用本机录音按钮录制")
    import numpy as np
    raw=np.frombuffer(wav,dtype='<i2',offset=44).astype('float32')
    peak,rms=(48,4) if offline else (140,24)
    if np.max(np.abs(raw))<peak or np.mean(raw*raw)<rms**2:
        raise InputError("录音接近无声，请检查麦克风静音键和输入音量。")

def prepare_local(wav):
    """Offline only. Remove DC and long dead air, raise a quiet voice and add breathing room."""
    import numpy as np
    raw=np.frombuffer(wav,dtype='<i2',offset=44).astype('float32')
    raw-=float(np.mean(raw))
    # Ignore isolated mouse clicks when estimating level. 20 ms windows, never
    # gate the middle of a sentence, and never apply this gain to remote audio.
    blocks=raw[:len(raw)//320*320].reshape((-1,320))
    rms=np.sqrt(np.mean(blocks*blocks,axis=1))
    ref=float(np.partition(rms,-5)[-5])
    if ref<7:
        raise InputError("录音接近无声，或只有瞬时杂音。请检查静音键和麦克风选择。")
    voiced=np.flatnonzero(rms>=max(5,min(130,ref*.025)))
    begin=max(0,int(voiced[0])*320-4000)
    end=min(len(raw),(int(voiced[-1])+1)*320+4000)
    part=raw[begin:end]
    amplitude=np.abs(part)
    peak=float(np.partition(amplitude,-16)[-16])
    if peak<20:raise InputError("声音太轻，请调高麦克风输入音量。")
    # Changing an already clear waveform can turn a correct short sentence into
    # a homophone. Preserve normal input, including its silence, byte-for-byte.
    if peak>=4400 or ref>=1300:
        return wav
    samples=part*max(1,min(148,18300/peak))
    room=480000-len(samples)
    lead=min(max(0,room//3),1600)
    samples=np.pad(samples,(lead,min(7200,max(0,room-lead))))
    pcm=np.clip(np.rint(samples),-32768,32767).astype('<i2').tobytes()
    return wav[:4]+struct.pack('<I',len(pcm)+36)+wav[8:40]+struct.pack('<I',len(pcm))+pcm


def local(wav,ok,*,probe=False):
    if not verified_helper():
        raise InputError("本机识别程序缺失或已变更，请使用原版文件")
    if not ok():raise InputError("输入已取消")
    pending=b"" if probe else prepare_local(wav)
    args=[str(EXE)]+(["--self-test"] if probe else [])
    with subprocess.Popen(args,executable=str(EXE),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                     cwd=str(EXE.parent),creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        end=time.monotonic()+22
        try:
            while True:
                try:raw,_=proc.communicate(input=pending,timeout=.20);break
                except subprocess.TimeoutExpired:
                    if not ok() or time.monotonic()>end:raise InputError("本次本机识别已停止或超时")
                    pending=None
        finally:
            if proc.poll() is None:proc.kill();proc.communicate()
    if proc.returncode==2:raise InputError("Windows 缺少简体中文桌面识别器。打开系统设置 → 时间和语言 → 语言和区域 → 中文语言选项，检查语音识别包。")
    if proc.returncode==7:raise InputError("有中文识别器，但没有中文系统合成声音用于自检。仍可用麦克风听写。")
    if proc.returncode==8:raise InputError("Windows 检出了声音，但没有足够把握转成文字。请说完整一句，或改用原始拾音重录。")
    if proc.returncode==9:raise InputError("Windows 检出了语音，但未完成断句。说完后留半秒再按「说完了」。")
    if proc.returncode==10:raise InputError("Windows 收到了录音，但没有找到语音段。请检查麦克风选择，或改用原始拾音重录。")
    if proc.returncode!=0:raise InputError("Windows 识别没有完成。请检查简体中文语音语言包")
    text=[];conf=[]
    for row in raw.decode('utf-8-sig').splitlines():
        if '\t' in row:
            score,s=row.split('\t',1)
            conf.append(float(score));text.append(s)
    return "，".join(text),("本机识别，部分字可信度较低，请校对。" if conf and min(conf)<.55 else "本机识别，请校对后再发送。")

def selftest(ok):
    if not LOCK.acquire(False):raise InputError("上一次听写还没结束")
    try:
        words,_=local(None,ok,probe=True)
        if not ok():raise InputError("自检已取消。")
        if not words:raise InputError("中文语音引擎已启动，但没有识别出测试句。")
        match=re.sub(r"[，。？?\s]","",words)=="现在能听清楚我说的话吗"
        note="Windows 中文自检通过" if match else "Windows 有返回，但测试句有出入"
        return dict(ok=True,match=match,message=note+"，识别到「"+words[:42]+"」。未使用麦克风。")
    except InputError:raise
    except Exception:raise InputError("无法完成本机自检。请检查中文语音包和本机识别组件。") from None
    finally:LOCK.release()


def online(wav,info,ok):
    if info.get("cost") is not True or info.get("send") is not True or info.get("model")!=MODEL:raise InputError("请确认仅上传这一段语音和计费")
    if not all(isinstance(info.get(k,""),str) for k in ("key","space")):raise InputError("请检查千问设置")
    space=info.get("space","").strip()
    secret=(info.get("key","") or os.getenv("DASHSCOPE_API_KEY","")).strip()
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,61}[a-z0-9]',space) or not re.fullmatch(r'[A-Za-z0-9_.~+/=-]{12,1536}',secret):
        raise InputError("请填百炼北京的业务空间 ID 和 API Key，或配置 DASHSCOPE_API_KEY")
    root="https://"+space+".cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
    part=dict(type='input_audio',input_audio={"data":"data:audio/wav;base64,"+base64.b64encode(wav).decode("ascii")})
    body=dict(model=MODEL,input=dict(messages=[dict(role="user",content=[part])]),
              parameters=dict(format="wav",sample_rate="16000",vocabulary=TERMS))
    with requests.Session() as session:
        session.trust_env=False
        if not ok():raise InputError("已取消，没有继续上传")
        ticket=info.get("_meter")
        if ticket is not None:ticket.sent()
        with session.post(root,headers={"Authorization":"Bearer "+secret,"X-DashScope-SSE":"disable"},
                     json=body,allow_redirects=False,stream=True,timeout=(4,21)) as res:
            if res.status_code!=200:raise InputError('千问没有返回结果 · HTTP '+str(res.status_code)+'。请核对北京地域、模型和额度。')
            raw=bytearray()
            for block in res.iter_content(8192):
                if not ok() or len(raw)+len(block)>300000:raise InputError("请求中止")
                raw.extend(block)
    result=json.loads(raw)
    if ticket is not None:ticket.complete(result)
    out=result.get("output") or {}
    rows=out.get("sentences") or [out.get("sentence") or {}]
    words="".join(row.get("text") or "" for row in rows)
    if secret in words:raise InputError("返回内容异常")
    return words,"千问已返回。请校对后再发送。"

def convert(wav,info,ok):
    if not LOCK.acquire(False):raise InputError("上一次听写还没结束")
    try:
        check(wav,offline=info.get("mode")=="windows")
        if info.get('digest')!=hashlib.sha256(wav).hexdigest():raise InputError("音频变化，请重新确认")
        if not ok():raise InputError("已停止语音输入")
        if info.get('mode')=='windows':txt,note=local(wav,ok)
        elif info.get('mode')=='qwen':txt,note=online(wav,info,ok)
        else:raise InputError("请选择识别方式")
        if not ok():raise InputError("输入已取消，不会发送到对话")
        txt=" ".join(txt.split())
        if not txt:
            if info.get("mode")=="windows":
                raise InputError("Windows 没能转成文字。请点「自检」，或改用原始拾音重录一句完整的普通话。")
            raise InputError("千问未返回文字。请检查麦克风和环境噪声后再录。")
        if len(txt)>600:raise InputError("这段太长，请分段说。")
        return {"ok":True,"text":txt,"message":note}
    except InputError:raise
    except Exception:raise InputError("听写未完成，不会自动重试或改用其他服务。") from None
    finally:LOCK.release()
