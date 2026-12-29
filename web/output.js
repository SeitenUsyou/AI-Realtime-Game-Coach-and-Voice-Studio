"use strict";
// Pure helpers shared by the desktop page and the static demo. No speech or media permissions on load.
const CueOutput = (() => {
  const modes = ["voice", "pop", "pip", "text"];
  const concrete = id => typeof id === "string" && id.length > 0 && !["default","communications"].includes(id);
  function settings(v) {
    return {
      mode: modes.includes(v?.mode) ? v.mode : "voice",
      device: concrete(v?.device) ? v.device : "",
      volume: Number.isFinite(v?.volume) ? Math.min(100, Math.max(0, Math.round(v.volume))) : 75
    };
  }

  // File playback can choose an output. SpeechSynthesisUtterance has no portable sink selector.
  async function route(audio, id) {
    if (id === "") return true;
    if (!concrete(id) || typeof audio.setSinkId !== "function") return false;
    try {
      await audio.setSinkId(id);
      return audio.sinkId === id;
    } catch {return false;}
  }

  function same(a, b) {
    if (!a || !b?.playing || !a.playing || a.source !== b.source) return false;
    if (a.source === "feed") {
      const secs = x => x.clock.split(":").reduce((v,i) => v*60+Number(i), 0);
      const dt = secs(b)-secs(a);
      return dt >= 0 && dt < 8 && (a.hp===0)===(b.hp===0) && (a.hp<=30)===(b.hp<=30)
        && Math.abs(a.hp-b.hp)<=8 && ["level","allies","enemies","combat","unspent"].every(k=>a[k]===b[k]);
    }
    if (a.match_id !== b.match_id || a.id !== b.id || a.dead !== b.dead) return false;
    if (a.source !== "lol") return true;
    if (!a.match_id || b.fresh !== true) return false;
    if (a.key !== "ai") return a.key === b.key && a.id > 0;
    return (a.hp<=30)===(b.hp<=30) && Math.abs(a.hp-b.hp)<=20 && a.level===b.level &&
      b.gold >= a.gold-100 && a.alive?.every((n,i)=>n[0]===b.alive?.[i]?.[0]);
  }

  // An old request cannot regain time via clock changes, wake-from-sleep or a delayed reply.
  function deadline(x, started, received) {
    if (!["lol","feed"].includes(x.source)) return Infinity;  // user-paced demo
    const budget = x.source==="feed" ? 8 : x.speak_for;
    if (!Number.isFinite(budget) || budget<=0) return -Infinity;
    return Math.min(started+8000, (x.key==="ai" ? received : started)+budget*1000);
  }

  // Two tiny non-musical sound effects. Render to a WAV for the same routing as a spoken take.
  function blip(kind) {
    const rate=24000, count=kind==="pip" ? 3 : 2, gap=kind==="pip" ? .086 : .115;
    const span=kind==="pip" ? .063 : .096, n=Math.ceil((gap*(count-1)+span)*rate);
    const bytes=new ArrayBuffer(44+2*n), v=new DataView(bytes);
    const ascii=(at,s)=>[...s].forEach((c,i)=>v.setUint8(at+i,c.charCodeAt(0)));
    ascii(0,"RIFF"); v.setUint32(4,36+2*n,true); ascii(8,"WAVEfmt ");
    v.setUint32(16,16,true); v.setUint16(20,1,true); v.setUint16(22,1,true);
    v.setUint32(24,rate,true); v.setUint32(28,rate*2,true); v.setUint16(32,2,true);
    v.setUint16(34,16,true); ascii(36,"data"); v.setUint32(40,2*n,true);
    for(let i=0;i<n;i++) {
      const t=i/rate, k=Math.floor(t/gap), x=t-k*gap;
      if(k>=count || x>=span) continue;
      const u=x/span, env=Math.sin(Math.PI*u)**2 * Math.exp(-1.8*u);
      const phase=kind==="pip" ? (935+42*k)*x+75*x*u : (475+80*k)*x+198*x*u;
      v.setInt16(44+i*2,Math.round(18400*env*Math.sin(Math.PI*2*phase)),true);
    }
    return bytes;
  }
  return {concrete, settings, route, same, deadline, blip};
})();
if (typeof module !== "undefined") module.exports = CueOutput;
