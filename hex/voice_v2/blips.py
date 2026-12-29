"""Short, original UI chirps. Mono signed PCM16. No TTS, voice file, or music."""
import math
from array import array
from functools import lru_cache

RATE=24000
STYLES={'bubble':'啵啵 · 轻巧三声','chirp':'啾啾 · 软萌两声','quiet':'只看字幕'}
LEVELS=(12,22,35,50,70)

@lru_cache(maxsize=12)
def signal(style,level):
    if style not in STYLES or level not in LEVELS:
        raise ValueError('未知的提示音')
    if style=='quiet':return b''
    pcm=array('h')
    # Each burst is a pitch sweep with a rounded attack and a short release.
    # No samples. No stable note sequence. Leave short gaps to cut through game audio.
    bursts=([(78,660,970,.95,32),(76,735,1090,.88,30),(117,800,1240,.76,0)] if style=='bubble'
            else [(113,550,1110,.95,42),(158,690,1260,.81,0)])
    for duration,start,peak,gain,rest in bursts:
        n=round(RATE*duration/1000)
        phase=0.
        for i in range(n):
            t=i/(n-1)
            arc=(1-math.exp(-7*t))*(1-.26*t) if style=='bubble' else math.sin(math.pi*t**.72)*.77+.19*t
            hz=start+(peak-start)*arc
            phase+=2*math.pi*hz/RATE
            env=math.sin(math.pi*t**.78)**1.2
            overtone=.12*math.sin(phase*2+.12)+.026*math.sin(phase*3) if style=='bubble' else .19*math.sin(2*phase+.35)
            pcm.append(round((math.sin(phase)+overtone)*env*gain*(level/100)*23000))
        pcm.extend([0]*int(RATE*rest/1000))
    if __import__('sys').byteorder!='little':pcm.byteswap()
    return pcm.tobytes()
