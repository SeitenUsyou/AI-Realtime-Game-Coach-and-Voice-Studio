"""Caption / cloud adapters. IndexTTS retains its own speaker and prosody code."""
import time
import threading
import cloud_speech as cloud
import blips
import coach_subtitles as subs
import session_player
import coach_audio
import output_device as device
import speech_text

MODES=('caption','cloud','indextts25')
DEFAULTS={'voice_modes_v1': True,'audio_output':device.NONE,'blip':'bubble','blip_level':35,'caption_height':subs.DEFAULT_HEIGHT,'caption_size':subs.DEFAULT_SIZE,'cloud_model':'speech-2.8-turbo',
          'cloud_voice':'danya_xuejie','cloud_speed':1.05}
CHOICES={'tts_engine':MODES,'blip':tuple(blips.STYLES),'blip_level':blips.LEVELS,'caption_height':subs.HEIGHTS,'caption_size':subs.SIZES,'cloud_model':tuple(cloud.MODELS),
         'cloud_voice':tuple(cloud.VOICES),'cloud_speed':(.9,1.,1.05,1.1,1.15,1.2)}
MODE_LOCK=threading.RLock()

def normalize(cfg,stored):
    # Older builds wrote indextts25 on every save regardless of the user's preference.
    # First launch starts with the subtitle and no hardware output selected.
    if stored.get('voice_modes_v1') is not True:
        cfg.update(DEFAULTS,tts_engine='caption')
    for k,choices in CHOICES.items():
        if cfg.get(k) not in choices or isinstance(cfg.get(k),bool):
            cfg[k]=DEFAULTS.get(k,'caption')
    if not device.valid(cfg.get('audio_output')):cfg['audio_output']=device.NONE
    cfg.pop('win_voice',None)
    cfg['voice_modes_v1']=True

def profile(cfg):
    return blips.STYLES[cfg['blip']]

def can_caption(voice,cfg):
    return cfg['tts_engine']=='caption' or cfg['tts_engine']=='cloud' and cfg.get('_session',voice.cloud).get()[0] is None

def status(voice,cfg,lease):
    acct,reason=voice.cloud.get()
    selected=cfg['tts_engine']
    active=bool(acct and selected=='cloud')
    label=acct.label if active else 'IndexTTS 2.5' if selected=='indextts25' else '仅字幕' if selected=='cloud' else profile(cfg)
    return dict(output=voice.outputs.current(cfg.get("audio_output",device.NONE)),
                label=label,release=lease,subtitle=voice.board.state(),blips=list(blips.STYLES.items()),
                cloud_active=active,cloud_armed=bool(voice.cloud.account is not None),
                cloud_note=reason if selected=='cloud' else '',
                models=list(cloud.MODELS.items()),voices=list(cloud.VOICES.items()))

def play(voice,settings,text,stop,started,sink):
    """A cloud error before playback can fall back once. Never replay after the first write."""
    t0=time.monotonic()
    meter=None
    def onset(_):
        if meter is not None:meter.mark(device=True)
        started(max(1,round((time.monotonic()-t0)*1000)))
    def elapsed(r,mode,label,reason=''):
        return dict(r,used_mode=mode,voice_label=label,fallback=reason,cached=False)
    def cancelled():
        return dict(ok=False,stopped=True,error='',first_ms=0)
    if stop():return cancelled()
    plain=speech_text.prepare(text,phonetic=False)
    fallback=''
    if settings['tts_engine']=='cloud':
        session=settings.get('_session',voice.cloud)
        account,fallback=session.get()
        if settings.get("sensitive") or cloud.unsafe(text) or cloud.unsafe(plain):
            fallback='疑似含识别信息或超长，已留在本机'
        elif account and not sink:
            fallback='设备已断开，未发出合成请求'
        elif account:
            if stop():return cancelled()
            ticket=voice.clips.start()
            collected=bytearray() if ticket is not None else None
            factory=settings.get("_charge")
            if factory:
                meter=factory(account.model,plain,account.preset=="custom")
            receiver=cloud.receive if not meter else lambda *args:cloud.receive(*args,meter=meter)
            try:
                res=session_player.speak(account,(plain,settings['cloud_speed']),
                    should_stop=lambda:stop() or account.disabled.is_set(),
                    sink=sink,timeout=3.,first_timeout=2.4,
                    on_start=onset,receiver=receiver,collect=collected)
            finally:
                if meter is not None:meter.played()
            if stop() or res.get('stopped') or account.disabled.is_set():return cancelled()
            if res['ok'] or res.get('first_ms') or res.get('device_attempted'):
                if not res['ok'] and res.get('first_ms'):
                    res['error']='云端语音中断，已停止本句，不重复播放'
                if res['ok'] and collected and not res.get('error'):
                    voice.clips.finish(ticket,cloud.RATE,collected,settings.get("clip_label","语音"))
                return elapsed(res,'cloud',account.label)
            fallback=res.get('error') or '云端没有返回声音'
            session.fail(account,fallback)
    if stop():return cancelled()
    # Publish on first write or explicitly in text-only mode. Never call an OS voice.
    # A spoken response never gets a notification tone, including a cloud failure.
    key=settings['blip'] if settings['tts_engine']=='caption' else 'quiet'
    quiet=key=='quiet' or not sink
    if not quiet:
        pcm=blips.signal(key,settings['blip_level'])
        if stop():return cancelled()
        res=coach_audio.play_clip(blips.RATE,pcm,stop,lambda _:settings['publish'](True),sink)
        if stop() or res.get('stopped'):return cancelled()
        if res.get('ok'):
            return elapsed(res,'caption',profile(settings),fallback)
        if res.get('first_ms'):
            return elapsed(res,'caption',profile(settings),fallback)
    if stop():return cancelled()
    if not settings["publish"](False):return cancelled()
    res=dict(ok=True,stopped=False,first_ms=0,error='',text_only=True)
    return elapsed(res,'caption','仅字幕' if key=='quiet' else '仅字幕 · 未播放提示音',fallback)
