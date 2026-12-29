"""Local-only chat routing. IndexTTS's game lease and the chat lease share a process."""
import os
import threading
import time
import speech_route as route

PREF=dict(mode='follow',output='follow',actor='follow',preset='follow')
def preferences(raw,actors):
    out=dict(PREF)
    if not isinstance(raw,dict):return out
    if raw.get('mode') in route.MODES:out['mode']=raw['mode']
    if raw.get('preset') in ('A','B','C'):out['preset']=raw['preset']
    if isinstance(raw.get('actor'),str) and raw['actor'] in actors:out['actor']=raw['actor']
    if 'output' in raw and raw['output']!='follow':
        out['output']=raw['output'] if route.device.valid(raw['output']) else route.device.NONE
    return out

def actor(cfg):
    a=cfg.get('chat_voice',PREF)['actor']
    return cfg['char_id'] if a=='follow' else a

def options(cfg,voice,session):
    d=cfg.get('chat_voice',PREF)
    resolved={k:cfg[k] for k in route.CHOICES}
    resolved['char_id']=actor(cfg)
    for field,key in [('mode','tts_engine'),('output','audio_output'),('preset','preset')]:
        resolved[key]=cfg[key] if d[field]=='follow' else d[field]
    resolved['_session']=session if d['mode']=='cloud' else voice.cloud
    if d['mode']=='follow' and resolved['tts_engine']=='cloud' and resolved['char_id']!=cfg['char_id']:
        # Following someone else's paid voice could read a line as the wrong character.
        resolved['_session']=route.cloud.Session()
        resolved['_session'].reason='局外选了不同角色，请改用独立云端并确认这位角色的音色。'
    return resolved

class RoomSound:
    def __init__(self,base,blocked):
        self.guard=threading.RLock()
        self.blocked=blocked
        self.session=route.cloud.Session()
        self.borrowed=False
        self.wait_job=""
        self.hint=""
        self.base=base

    def view(self,cfg,voice):
        p=cfg.get("chat_voice",PREF)
        x=options(cfg,voice,self.session)
        cloud,reason=x['_session'].get()
        active=x['tts_engine']=='cloud' and cloud is not None
        return {**p,'resolved':x['tts_engine'],'effective':x['audio_output'],'hint':self.hint,
                'waiting':bool(self.wait_job),'leasing':self.borrowed,
                'active':active,'label':cloud.label if active else '',
                'cloud_note':reason if x["tts_engine"]=='cloud' else '',
                'authorized':self.session.account is not None,
                'endpoint':voice.outputs.current(x['audio_output'])}

    def end(self,cfg):
        with self.guard:
            self.session.reset()
            self.wait_job=""
            self.hint=""
            if self.borrowed:
                self.borrowed=False
                if cfg["tts_engine"]!="indextts25":
                    self.base.detach_index()

    def interrupt(self,job):
        with self.guard:
            if job==self.wait_job:self.wait_job=""
            self.hint=""

    def request(self,cfg,voice,text,job,timeout=100.0,*,direct=None):
        with self.guard:
            if self.blocked() or not cfg.get("voice_enabled") or voice.off:return False
            x=options(cfg,voice,self.session)
            if direct:x.update(direct)
            selected=x["audio_output"]
            if not route.can_caption(voice,x) and not voice.outputs.current(selected,True)["ready"]:
                self.hint="局外输出设备未就绪。仅显示文字，不向其他设备改播。"
                return False
            epoch=voice.mute_epoch
            def permit():
                return not self.blocked() and voice.mute_epoch==epoch and not voice.off and cfg.get("voice_enabled") and job not in voice.cancelled
            def queue():
                with voice.cond:
                    if (not permit() or voice.preview_lock.locked()
                            or any(o and o["src"]!="局外聊天" for o in [voice.cur,*voice.queue])):return False
                    return voice.say(text,3,"局外聊天",job=job,force=True,limit=120,again=False,mute_epoch=epoch,chat_audio=x)
            if x["tts_engine"]!="indextts25":return queue()
            wav=reference(self.base,cfg,x)
            if not os.path.isfile(wav):
                self.hint="这个角色的本地参考音缺失，请换一组参考音或改用哔哔字幕。"
                return False
            if cfg['tts_engine']!='indextts25' and not self.borrowed:
                result=self.base.ensure_indextts_server()
                if not result.get('ok'):
                    if result.get('owned'):self.base.detach_index()
                    self.hint=result.get("message") if result.get("pressure") else "无法启动本地角色，文字仍可看。请检查语音服务。"
                    return False
                self.borrowed=True
            if self.base.index_ready(.15):return queue()
            # The game queue stays free while a private voice server warms up.
            self.wait_job=job
            self.hint="正在加载局外 IndexTTS。就绪后只读当前这一句。"
            def warm():
                until=time.monotonic()+timeout
                while self.wait_job==job and permit() and time.monotonic()<until:
                    if self.base.index_ready(.25):
                        with self.guard:
                            if self.wait_job==job:
                                self.wait_job=""
                                self.hint="" if queue() else "这句已取消，未继续播报。"
                        return
                    time.sleep(.3)
                with self.guard:
                    if self.wait_job!=job:return
                    self.wait_job=""
                    self.hint="已取消等待。" if not permit() else "加载超时，保留文字。这句不会在之后补播。"
                    if self.borrowed:
                        self.borrowed=False
                        if cfg["tts_engine"]!="indextts25":self.base.detach_index()
            threading.Thread(target=warm,name="chat-index-ready",daemon=True).start()
            return True

def reference(base,cfg,options):
    cid,preset=options['char_id'],options['preset']
    if (cid,preset)==(cfg["char_id"],cfg["preset"]):return base.get_active_ref()[0]
    return base.CHAR_MAP[cid]["presets"][preset][1]
