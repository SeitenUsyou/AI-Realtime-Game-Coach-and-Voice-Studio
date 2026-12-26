"use strict";
// Only used by the web demo. It replays frames that tools/build_site.py recorded from the real program.
(() => {
  const data = fetch("demo.json").then(r => r.json());
  let last = 0;
  window.staticApi = async (name, body) => {
    const {status, frames, starts, sample, reviews} = await data, lang = body.lang === "en" ? "en" : "zh";
    if (name === "status") return {...status, habits: status.habits[lang]};
    if (name === "live") {
      const frame = {...frames[lang][body.step % frames[lang].length]};
      if (frame.key === "start" && body.habit) Object.assign(frame, starts[lang][body.habit]);
      frame.announce = frame.id > 0 && frame.id !== last;
      if (frame.id) last = frame.id;
      return frame;
    }
    if (name === "sample") return sample;
    if (name === "preview") return {line: body.text.replace(/^\s*[\[【][^\]】]{1,16}[\]】]\s*/, ""), tone: "calm", actual: "system"};
    const known = name === "review" && reviews[lang].find(r => r.facts.kda === body.match.kda && String(r.facts.kp) === String(body.match.kp));
    if (known) return known;
    throw Error(WORDS[lang].webOnly);
  };
})();
