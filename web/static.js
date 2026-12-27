"use strict";
// Only used by the web demo. It replays frames that tools/build_site.py recorded from the real program.
(() => {
  const data = fetch("demo.json").then(r => r.json());
  const spoken = fetch("voice/lines.json").then(r => r.json()), bare = text => text.replace(/^\s*[\[【][^\]】]{1,16}[\]】]\s*/, "").trim();
  let last = 0;
  window.staticVoice = async (voice, text, signal) => {
    const clip = (await spoken)[bare(text)];
    return clip ? fetch(`voice/${voice}-${clip}.mp3`, {signal}) : null;
  };
  window.staticApi = async (name, body) => {
    const {status, frames, starts, samples, reviews, books} = await data, lang = body.lang === "en" ? "en" : "zh";
    if (name === "status") return {...status, habits: status.habits[lang]};
    if (name === "live") {
      const frame = {...frames[lang][body.step % frames[lang].length]};
      if (frame.key === "start" && body.habit) Object.assign(frame, starts[lang][body.habit]);
      frame.announce = frame.id > 0 && frame.id !== last;
      if (frame.id) last = frame.id;
      const match = "demo" + Math.floor(body.step / frames[lang].length), seen = body.match === match ? body.since : 0;
      frame.book = {match, rev: frame.rev, notes: books[lang].filter(n => n.rev > seen && n.rev <= frame.rev)};
      return frame;
    }
    if (name === "sample") return samples[lang];
    if (name === "preview") return {line: bare(body.text), tone: "calm", actual: "system"};
    const known = name === "review" && reviews[lang].find(r => r.facts.kda === body.match.kda && String(r.facts.kp) === String(body.match.kp));
    if (known) return known;
    throw Error(WORDS[lang].webOnly);
  };
})();
