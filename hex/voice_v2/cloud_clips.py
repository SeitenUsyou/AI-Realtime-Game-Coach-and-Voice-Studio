"""Only complete cloud clips; no text, disk path, name of speaker, or recording is retained."""
import io
import secrets
import threading
import time
import wave

class Clips:
    def __init__(self):
        self.guard=threading.Lock()
        self.entries=[]
        self.generation=0
        self.enabled=False

    def toggle(self,on):
        with self.guard:
            self.entries=[]
            self.enabled=on
            self.generation+=1

    def prune(self):
        self.entries=[e for e in self.entries if time.monotonic()-e[0]<600][-5:]

    def status(self):
        with self.guard:
            self.prune()
            return {"on":self.enabled,"rows":[dict(id=tag,name=source,when=when,seconds=round(len(samples)/(hz*2),1))
                for _,tag,source,when,hz,samples in reversed(self.entries)]}

    def start(self):
        with self.guard:return self.generation if self.enabled else None

    def finish(self,token,hz,raw,source):
        with self.guard:
            if token!=self.generation or not self.enabled:return
            if not 8000<=hz<=48000 or not raw or len(raw)>4*1024*1024 or len(raw)%2:return
            self.entries.append((time.monotonic(),secrets.token_hex(14),source,time.strftime("%H:%M:%S"),hz,bytes(raw)))
            self.prune()

    def export(self,tag):
        with self.guard:
            self.prune()
            for _,ident,source,when,hz,pcm in self.entries:
                if tag==ident:
                    b=io.BytesIO()
                    with wave.open(b,'wb') as w:
                        w.setparams((1,2,hz,0,"NONE",""));w.writeframes(pcm)
                    return b.getvalue()
        return None
