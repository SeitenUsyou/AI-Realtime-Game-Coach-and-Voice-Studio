// Browsers slow down page timers while a full-screen game covers the tab. Worker timers keep their pace.
setInterval(() => postMessage(0), 1000);
