"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector("meta[name=session]").content;
const fields = {champ:"champ_", result:"result", kda:"kda_", kp:"kp_", rich_deaths:"rich_deaths", short_lives:"short_lives"};
let statusInfo, keys, mode="demo", step=0, paused=false, tab="live", revision=0, line=null;
let report=null, extra={}, timer, running=false, autoplay=false, current=null, inFlight=null, serial=0;
const clips={}, logs=[];

/* ---------- settings kept in this browser ---------- */
function load(key, fallback) {
  try {return JSON.parse(localStorage.getItem("gameVoice."+key)) ?? fallback;}
  catch {return fallback;}
}
function save(key, val) {try {localStorage.setItem("gameVoice."+key,JSON.stringify(val));}catch {note(T("noSave"));}}
let lang = new URLSearchParams(location.search).get("lang") || load("lang",null) || ((navigator.language||"").startsWith("zh")?"zh":"en");
if(!WORDS[lang]) lang="en";
function T(key, values={}) {return (WORDS[lang][key]??key).replace(/\{(\w)\}/g,(m,k)=>values[k]??m);}
const moodName = key => MOOD_NAMES[lang][key]||key;

function node(tag,text="",name) {
  const elem = document.createElement(tag);
  elem.textContent = text; if(name) elem.className=name;
  return elem;
}
function note(text, action) {
  clearTimeout(timer);
  $("toast").hidden=false; $("toast").firstElementChild.textContent=text;
  const button=$("toast").lastElementChild; button.hidden=!action;
  button.onclick=()=>{$("toast").hidden=true;action?.();};
  timer=setTimeout(()=>$("toast").hidden=true, action?12000:4500);
}
async function call(name, body={}, signal) {
  if (window.staticApi) return window.staticApi(name, body);
  const response = await fetch("/api/"+name, {method:"POST",signal,headers:{"X-Studio":token,"Content-Type":"application/json"},body:JSON.stringify(body)});
  if (!response.ok) throw Error((await response.json()).error || T("refresh"));
  return response.headers.get("Content-Type").startsWith("audio/") ? response : response.json();
}
const api = (name, body={}, signal) => call(name, {lang, ...body}, signal);
function bind(id, action) {
  $(id).onclick=async()=>{
    try { await action(); }
    catch (err) { if(err.name!=="AbortError") note(err.message); }
  };
}
function go(id) {
  if (tab!==id && !(tab==="live" && autoplay && mode==="lol")) stop();
  tab=id;
  document.querySelectorAll("main>section").forEach(el=>el.hidden=el.id!==id);
  if(id==="review")$("toast").hidden=true;
  document.querySelectorAll("nav button").forEach(el=>el.classList.toggle("on",el.dataset.tab===id));
  if(id==="live") tick();
  window.scrollTo(0,0);
}
document.querySelectorAll("nav button").forEach(el=>el.onclick=()=>go(el.dataset.tab));

function translate() {
  document.documentElement.lang = lang==="zh"?"zh-CN":"en";
  document.title = T("title");
  document.querySelectorAll("[data-t]").forEach(el=>el.textContent=T(el.dataset.t));
  document.querySelectorAll("[data-hint]").forEach(el=>el.placeholder=T(el.dataset.hint));
  $("lang").textContent = lang==="zh"?"EN":"中文"; $("lang").lang = lang==="zh"?"en":"zh";
  $("script").placeholder=T("scriptHint"); $("script").setAttribute("aria-label",T("script"));
  if(!$("script").dataset.dirty) $("script").value=T("scriptFirst");
  $("fullGuide").href = lang==="zh"?"guide.html":"guide.en.html";
  const mood=$("mood").value||"auto";
  $("mood").replaceChildren(...Object.entries(MOOD_NAMES[lang]).filter(([k])=>k!=="system").map(([k,v])=>new Option(v,k)));
  $("mood").value=mood;
}
bind("lang",async()=>{
  lang=lang==="zh"?"en":"zh"; save("lang",lang); translate();
  const speaking=autoplay; await init(); if(report) await analyze();
  if(speaking && mode!=="bridge") {autoplay=true;autoLabel();}
});

/* ---------- live coach ---------- */
function sendToStudio(text,tone) {
  if (!text) return;
  if ($("script").dataset.dirty && !confirm(T("replace"))) return;
  $("script").value=text; $("script").dataset.dirty="yes";
  $("mood").value=MOOD_NAMES[lang][tone]?tone:"auto";
  $("progress").textContent=T("loaded");
  updateVoice(); go("voice");
}
function paintKeys(edit=false) {
  const names=T("keyNames").split(",");
  $("caps").replaceChildren(...Object.keys(statusInfo.keys).map((slot,i)=>{
    const label=node("label",names[i]), box=node("input");
    box.id="key"+slot; box.value=keys[slot]; box.maxLength=1; box.readOnly=!edit;
    box.onfocus=()=>box.select(); label.prepend(box); return label;
  }));
  $("keyTools").hidden=!edit; $("editKeys").textContent=edit?T("cancel"):T("edit");
}
bind("editKeys",()=>paintKeys($("keyTools").hidden));
function useKeys(next) {keys=next; save("keys",keys); paintKeys(); note(T("keysUsed"));}
bind("reset",()=>useKeys({...statusInfo.keys}));
bind("saveKeys",()=>{
  const next=Object.fromEntries(Object.keys(statusInfo.keys).map(k=>[k,$("key"+k).value.toUpperCase()]));
  if(new Set(Object.values(next)).size!==6 || Object.values(next).some(v=>!/^[A-Z0-9]$/.test(v))) throw Error(T("keysBad"));
  useKeys(next);
});
function record(x) {
  if(!x.playing || x.key==="idle" || logs[0]?.line===x.line) return;
  logs.unshift(x); logs.splice(6);
  $("history").replaceChildren(...logs.map(item=>{
    const div=node("div","","history "+(item.mood==="urgent"?"hot":"")), copy=node("button",T("dub"));
    copy.onclick=()=>sendToStudio(item.line,item.mood);
    div.append(node("time",item.clock),node("p",item.line),copy);return div;
  }));
}
function pips(id, pair) {
  $(id).replaceChildren(...Array.from({length:pair?.[1]||0},(_,i)=>node("i","",i<pair[0]?"up":"")));
  $(id).setAttribute("aria-label",pair?pair.join(" / "):"");
}
function display(x) {
  if(liveTicket && !CueOutput.same(liveTicket.frame,x))stop();
  line=x;
  $("call").textContent=x.line; $("why").textContent=x.why; $("clock").textContent=x.clock;
  $("hero").dataset.mood=x.playing?x.mood||"calm":"off";
  $("phase").textContent=!x.playing?(x.phase?T(x.phase):T("stale")):mode==="demo"?T("srcDemo"):mode==="lol"?T("playing"):T("src"+mode[0].toUpperCase()+mode.slice(1));
  $("copyCall").disabled=!x.playing;
  const known=x.playing && x.level!=null; $("board").hidden=!known;
  if(known) {
    $("champ").textContent=x.champ||""; $("level").textContent=T("level")+" "+x.level;
    $("hpBar").style.width=(x.hp??0)+"%"; $("hpBar").className=x.hp<=30?"low":"";
    $("hp").textContent=x.dead?T("respawn",{n:x.respawn}):x.hp==null?"—":T("hp")+" "+x.hp+"%";
    for(const k of ["kda","gold","cs"]) $(k).textContent=x[k]??"—";
    $("kp").textContent=x.kp==null?"—":x.kp+"%";
    pips("usPips",x.alive?.[0]); pips("themPips",x.alive?.[1]);
    $("board").querySelector("dl").hidden=!x.kda; $("board").querySelector(".sides").hidden=!x.alive;
  }
  if(mode==="lol") $("liveNote").textContent=T("lolNote")+(x.verified===false?" "+T("certNote"):"");
  record(x); window.beside?.show(x);
  if(x.ended) finished(x.ended).catch(err=>note(err.message));
  if(autoplay && !$("audioOut").open && x.announce && !(mode==="demo"&&paused)) speakLive(x).catch(err=>{autoplay=false;autoLabel();note(err.message);});
}
async function tick(ai=false) {
  if (running || !statusInfo || (tab!=="live" && !(autoplay&&mode==="lol") && mode!=="lol")) return;
  const rev=revision, t0=Date.now(), uptime=performance.now(); running=true; $("ask").disabled=true;
  try {
    const x=await api("live",{mode,step,keys,ai,habit:load("habit",null)?.key,pace:$("pace").value,...window.beside?.ask()});
    if(rev!==revision) return;
    x.until=CueOutput.deadline(x,t0,Date.now());
    x.uptime=CueOutput.deadline(x,uptime,performance.now());
    display(x);
    if(ai && mode==="demo") {paused=true;$("pause").textContent=T("resume");}
  } catch(e) {
    if(rev!==revision) return;
    if(ai){note(e.message);return;}
    display({clock:"--:--",line:T("noMatch"),why:e.message});
  } finally { running=false; $("ask").disabled=false; }
}
function autoLabel() {
  $("auto").hidden=mode==="bridge" || out.mode==="text";
  $("auto").textContent=out.mode==="voice" ? T(autoplay?"off":"on") : T(autoplay?"outStop":"outStart");
  $("auto").setAttribute("aria-pressed",String(autoplay));
}
function paintSources() {
  const list=[["demo",T("srcDemo")],["lol",T("srcLol")]];
  if(statusInfo.web) list.pop();
  if(statusInfo.feed) list.push(["feed",T("srcFeed")]);
  if(statusInfo.bridge) list.push(["bridge",T("srcBridge")]);
  $("sources").replaceChildren(...list.map(([id,name])=>{
    const button=node("button",name,id===mode?"on":""); button.setAttribute("aria-pressed",String(id===mode));
    button.onclick=()=>choose(id); return button;
  }));
}
function choose(id) {
  const keep=autoplay; mode=id; save("mode",id); step=0; restart();
  if(keep && id!=="bridge") {autoplay=true;autoLabel();}
}
function restart() {
  revision++;line=null;paused=false;logs.length=0;autoplay=false;stop();autoLabel();paintSources();
  const demo=mode==="demo", bridge=mode==="bridge";
  $("pause").hidden=$("advance").hidden=!demo; $("pause").textContent=T("pause");
  $("external").hidden=!bridge; $("ask").hidden=bridge || !statusInfo.model;
  $("liveNote").textContent=T(mode+"Note"); $("history").replaceChildren(node("p",T("logEmpty"),"muted"));
  window.beside?.reset().catch(err=>note(err.message));
  updateVoice(); tick();
}
bind("openVoice",()=>go("voice"));
$("liveSpeaker").onchange=()=>{stop();$("speaker").value=$("liveSpeaker").value;updateVoice();save("options",settings());};
$("pace").onchange=()=>save("pace",$("pace").value);
bind("pause",()=>{paused=!paused;$("pause").textContent=paused?T("resume"):T("pause");if(paused)stop();});
bind("advance",()=>{step=(Math.floor(step/8)+1)*8;tick();});
bind("copyCall",()=>sendToStudio(line?.line,line?.mood));
bind("auto",async()=>{
  autoplay=!autoplay;autoLabel();
  if(!autoplay) stop();
  else if(out.volume===0){autoplay=false;autoLabel();note(T("outMuted"),openOutput);}
  else if(line?.playing) {try {await speakLive(line,true);} catch(e){autoplay=false;autoLabel();throw e;}}
});
bind("ask",()=>tick(true));
function pulse() {
  if(running||!statusInfo) return;
  if(mode==="demo") {if(paused||tab!=="live")return;step++;}
  tick();
}
try {new Worker("tick.js").onmessage=pulse;} catch {setInterval(pulse,1000);}

/* ---------- one habit at a time ---------- */
const matches=()=>load("matches",[]);
function valueOf(facts,key) {
  if(!facts||!key) return null;
  const field={spend:"rich_deaths",regroup:"short_lives",join:"kp",follow:"kp"}[key];
  return field?facts[field]??null:Number(facts.kda.split("/")[1]);
}
const unit = key => key==="join"||key==="follow"?"%":"";
function paintHabit() {
  const habit=load("habit",null), all=statusInfo.habits;
  $("habitText").textContent=habit&&all[habit.key]?all[habit.key]:T("habitNone");
  $("habitSelect").replaceChildren(new Option(T("habitOff"),""),...Object.entries(all).map(([k,v])=>new Option(v,k)));
  $("habitSelect").value=habit?.key||"";
  const rows=habit?matches().filter(m=>valueOf(m.facts,habit.key)!=null).slice(0,8).reverse():[];
  $("habitDots").replaceChildren(...rows.map(m=>{const v=valueOf(m.facts,habit.key),dot=node("span",v+unit(habit.key));dot.title=m.facts.champ;return dot;}));
  if(habit&&!rows.length&&habit.value!=null) $("habitDots").append(node("small",T("habitFrom",{v:habit.value+unit(habit.key)})));
}
function setHabit(key,value) {if(key) save("habit",{key,value:value??null});else save("habit",null);paintHabit();}
$("habitSelect").onchange=()=>{const key=$("habitSelect").value;setHabit(key,valueOf(matches()[0]?.facts,key));};
async function finished(ended) {
  const {id,...facts}=ended, live=mode==="lol";
  if(live ? matches().some(m=>m.id===id) : finished.demo===revision+"/"+Math.floor(step/120)) return;
  if(!live) finished.demo=revision+"/"+Math.floor(step/120);
  const habit=load("habit",null);
  if(live) save("matches",[{id,at:Date.now(),facts,habit:habit?.key||null},...matches()].slice(0,50));
  await fill(facts,null,live?habit:null);
  if(live) {setHabit(report.habit,report.value);paintMatches();}
  note(T("autoReview"),()=>go("review"));
}
function paintMatches() {
  const rows=matches(); $("historyTools").hidden=!rows.length;
  if(!rows.length) return $("matches").replaceChildren(node("p",T("historyEmpty"),"muted"));
  const words={胜:T("win"),负:T("loss"),未知:T("unknown")}, table=node("div","","table");
  for(const m of rows.slice(0,12)) {
    const f=m.facts,row=node("button","","row");
    row.append(node("time",new Date(m.at).toLocaleDateString(lang==="zh"?"zh-CN":"en",{month:"short",day:"numeric"})),node("b",f.champ),
      node("span",words[f.result],f.result==="胜"?"good":""),node("span",f.kda),node("span",T("kp")+" "+f.kp+"%"),node("span",f.minutes?T("minutes",{n:f.minutes}):""),
      node("span",m.habit&&valueOf(f,m.habit)!=null?statusInfo.habits[m.habit]+" "+valueOf(f,m.habit)+unit(m.habit):"","why"));
    row.onclick=()=>fill(f).then(()=>window.scrollTo(0,0)).catch(e=>note(e.message)); table.append(row);
  }
  $("matches").replaceChildren(table);
}
bind("clearAll",()=>{if(confirm(T("clearAsk"))){save("matches",[]);paintMatches();paintHabit();}});
bind("exportAll",()=>saveFile("matches.json",matches()));

/* ---------- review ---------- */
const match=()=>({...extra,...Object.fromEntries(Object.entries(fields).map(([k,id])=>[k,$(id).value]))});
function showReview(value) {
  report=value; $("provider").textContent=value.source;
  $("report").replaceChildren(...[["good","good"],["fix","fix"],["drill","drill"],["voice","spoken"]].flatMap(([key,title])=>[node("small",T(title)),node("p",value[key],key)]));
  const p=value.progress; $("progressLine").hidden=!p; if(p){$("progressLine").textContent=p.text;$("progressLine").classList.toggle("good",p.better);}
  for(const id of ["copyReview","download","setHabit"]) $(id).disabled=false;
}
function invalidate(){
  report=null; $("report").replaceChildren(node("p",T("changed")));$("provider").textContent="";$("progressLine").hidden=true;
  for(const id of ["copyReview","download","setHabit"]) $(id).disabled=true;
}
Object.values(fields).forEach(id=>$(id).oninput=()=>{extra={};invalidate();});
async function analyze(ai=false, previous) {
  const input=match();$("aiReview").disabled=true;
  try{
    const result=await api("review",{match:input,keys,ai,previous:previous?.value==null?undefined:previous});
    if(JSON.stringify(input)===JSON.stringify(match()))showReview(result);
  }finally{$("aiReview").disabled=false;}
}
async function fill(row,review,previous) {
  for(const [k,id] of Object.entries(fields)) $(id).value=row[k]??"";
  extra=Object.fromEntries(["minutes","cs","mode"].filter(k=>row[k]!=null).map(k=>[k,row[k]]));
  invalidate();
  if(review)showReview(review);else await analyze(false,previous);
}
bind("analyze",()=>analyze());bind("aiReview",()=>analyze(true));
bind("sample",async()=>fill(await api("sample")));
bind("recap",async()=>{const r=await api("recap",{keys});await fill(r.match,r.review);});
bind("setHabit",()=>{setHabit(report.habit,report.value);note(T("habitSaved"));});
bind("import",()=>$("file").click());
$("file").onchange=async()=>{
  try {
    const f=$("file").files[0];if(!f)return;
    if(f.size>800000)throw Error(T("tooBig"));
    await fill(await api("import",{raw:await f.text()}));
  } catch(e){note(e.message);} finally{$("file").value="";}
};
bind("copyReview",()=>sendToStudio(report.voice,report.mood));
function saveFile(name,data) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  const a=node("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);
}
bind("download",()=>{const {facts,...rest}=report;saveFile("match-review.json",{facts,review:rest});});

/* ---------- voice studio ---------- */
function settings(){
  return {voice:$("speaker").value, mood:$("mood").value, speed:Number($("speed").value)/100,strength:Number($("strength").value)/100,
    seed:$("seed").value===""?null:Number($("seed").value)};
}
// Recorded sample voices exist only in the web demo, see demo/voice/README.md.
const coach = id => !!statusInfo?.coaches?.includes(id);
function updateVoice() {
  const s=settings(), sample=coach(s.voice), sys=sample||s.voice==="system"||!!statusInfo?.winVoices[s.voice], browser=s.voice==="browser", bridge=mode==="bridge";
  $("liveSpeaker").value=s.voice; outputSummary();
  $("voiceSummary").textContent=bridge?T("sumBridge"):T("speed")+" "+s.speed.toFixed(2)+" × · "+(browser?T("sumBrowser"):sample?T("sumCoach"):sys?T("sumSys"):T("sumActor")+" · "+Math.round(s.strength*100)+"%");
  $("length").textContent=$("script").value.length+" / 600";
  $("speedLabel").textContent=s.speed.toFixed(2)+" ×";$("strengthLabel").textContent=Math.round(s.strength*100)+"%";
  $("mood").disabled=$("strength").disabled=sys||browser;
  $("seedLine").hidden=sys||browser; $("sync").hidden=sys||browser||!statusInfo?.bridge;
  $("soundNote").textContent=browser?T("noteBrowser"):sample?T("noteCoach"):sys?T("noteSys"):T("noteActor");
  $("make").textContent=browser?T("preview"):T("make");
  for(const b of $("coaches").querySelectorAll("button")) b.setAttribute("aria-pressed",String(b.value===s.voice));
  $("engine").textContent=browser?"BROWSER":sample?"MP3":sys?"WINDOWS":statusInfo?.engine?T("engineOn"):T("engineOff");
}
$("script").oninput=()=>{$("script").dataset.dirty="yes";updateVoice();};
for(const id of ["speaker","speed","strength","mood","seed"]) $(id).oninput=()=>{updateVoice();save("options",settings());};
/* ---------- live alerts and the output shared with the studio ---------- */
let out = CueOutput.settings(load("output", {})), deviceRevision = 0, liveTicket = null, testTicket = null;
const modeText = () => T({voice:"outVoice",pop:"outPop",pip:"outPip",text:"outText"}[out.mode]);
function outputSummary() {
  $("outSummary").hidden = mode === "bridge";
  $("liveOutput").hidden = mode === "bridge";
  $("outSummary").textContent = out.mode === "text" ? modeText() :
    [modeText(), T(out.device?"outPinned":"outDefault"), out.volume+"%"].join(" · ");
  $("outVolume").value = out.volume;
  $("outPercent").textContent = out.volume+"%";
  document.querySelectorAll('[name="outputMode"]').forEach(el=>el.checked=el.value===out.mode);
  $("outDetail").textContent = T(out.mode==="voice"?"outVoiceDesc":out.mode==="text"?"outTextDesc":"outSoftDesc");
  $("quickVoice").hidden=mode==="bridge" || out.mode!=="voice";
  $("voiceSummary").hidden=mode!=="bridge" && out.mode!=="voice";
  $("coaches").hidden=!statusInfo?.coaches || out.mode!=="voice";
  autoLabel();
}
function reportOutput(text="", warn=false) {
  $("outReport").textContent=text;
  $("outReport").classList.toggle("warn",warn);
}
function changeOutput(next) {
  if(!("volume" in next) || next.volume===0) stop();
  out=CueOutput.settings({...out,...next});
  if(current) current.audio.volume=out.volume/100;
  save("output",out);
  if ("device" in next || "mode" in next || out.volume===0) autoplay=false;
  outputSummary();
  reportOutput("volume" in next ? (out.volume===0?T("outMuted"):"") : T("outClosed"));
}
async function listOutputs(picked=null) {
  const rev=++deviceRevision, list=$("outDevice"), media=navigator.mediaDevices;
  const supported=!!HTMLMediaElement.prototype.setSinkId;
  $("outPick").hidden=!supported || !media?.selectAudioOutput;
  $("outRefresh").hidden=!supported || !media?.enumerateDevices;
  list.replaceChildren(new Option(T("outDefault"),""));
  if (out.device) list.add(new Option(T("outPinPending"),out.device));
  list.value=out.device;
  $("outSupport").textContent=T("outWait");
  let devices=[];
  try {if(supported && media?.enumerateDevices) devices=await media.enumerateDevices();} catch {}
  if(rev!==deviceRevision || !$("audioOut").open) return;
  const seen=new Map();
  for(const d of [...devices,picked]) {
    if(d?.kind==="audiooutput" && d.label && CueOutput.concrete(d.deviceId))seen.set(d.deviceId,d.label);
  }
  list.replaceChildren(new Option(T("outDefault"),""));
  for(const [id,label] of seen)list.add(new Option(label,id));
  if(out.device && !seen.has(out.device))list.add(new Option(T("outPinPending"),out.device));
  list.value=out.device;
  $("outSupport").textContent=[!supported?T("outFeature"):!seen.size?T("outNoNames"):"",T("outWhy")].join(" ").trim();
}
function openOutput(){
  $("audioOut").showModal();
  reportOutput();
  outputSummary();
  return listOutputs();
}
for(const id of ["liveOutput","studioOutput"])bind(id,openOutput);
bind("closeOutput",()=>$("audioOut").close());
$("audioOut").onclose=()=>{deviceRevision++;if(testTicket===serial)stop();testTicket=null;};
bind("outRefresh",()=>listOutputs());
$("outDevice").onchange=e=>{deviceRevision++; changeOutput({device:e.target.value});};
bind("outPick",async()=>{
  const rev=++deviceRevision;
  try{
    const d=await navigator.mediaDevices.selectAudioOutput(out.device?{deviceId:out.device}:{});
    if(rev!==deviceRevision || !$("audioOut").open)return;
    if(d.kind!=="audiooutput" || !CueOutput.concrete(d.deviceId)) throw Error();
    changeOutput({device:d.deviceId});
    await listOutputs(d);
  }catch{if(rev===deviceRevision)reportOutput(T("outDenied"),true);}
});
document.querySelectorAll('[name="outputMode"]').forEach(el=>el.onchange=()=>changeOutput({mode:el.value}));
$("outVolume").oninput=e=>changeOutput({volume:Number(e.target.value)});
bind("outTest",async()=>{
  stop(); const ticket=serial; testTicket=ticket;
  reportOutput();
  try {
    if(out.volume===0)return reportOutput(T("outMuted"));
    if(await playMedia(alertBlob(),ticket))reportOutput(T("outTested"));
  }catch(e){if(ticket===serial)reportOutput(e.message,true);}
});
bind("outSilence",()=>{stop();reportOutput(T("stopped"));});
navigator.mediaDevices?.addEventListener?.("devicechange",()=>{
  if(out.device) {
    autoplay=false;stop();autoLabel();
    if($("audioOut").open)reportOutput(T("outChanged"),true);
    else note(T("outChanged"),openOutput);
  }
  if($("audioOut").open)listOutputs();
});
window.addEventListener("pagehide",()=>{autoplay=false;stop();autoLabel();});
function alertBlob(){
  return new Blob([CueOutput.blip(out.mode==="pip"?"pip":"pop")],{type:"audio/wav"});
}
function validTicket(ticket) {
  if(ticket!==serial)return false;
  if(!liveTicket)return true;
  const {frame,rev}=liveTicket;
  return rev===revision && Date.now()<frame.until && performance.now()<frame.uptime && CueOutput.same(frame,line);
}
async function preflight(ticket, signal) {
  if(!validTicket(ticket))return false;
  const frame=liveTicket?.frame;
  if(frame?.source==="lol") {
    const {id,match_id,key,dead,ai_ticket}=frame;
    const check=await api("cue-check",{id,match_id,key,dead,ai_ticket},signal);
    if(check.current!==true)return false;
  }
  return validTicket(ticket);
}
function releaseAudio() {
  if(!current)return;
  const {audio,owned}=current;
  current=null;
  audio.onpause=audio.onended=audio.onerror=audio.onplaying=null;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  if(owned) URL.revokeObjectURL(owned);
}
async function playMedia(src,ticket,rate=1,signal) {
  if(!validTicket(ticket))return false;
  const owned=typeof src==="string" ? null : URL.createObjectURL(src);
  const audio=new Audio(owned || src);
  current={audio,owned};
  audio.volume=out.volume/100;
  audio.playbackRate=audio.defaultPlaybackRate=rate;
  audio.onerror=()=>{if(current?.audio===audio){releaseAudio();liveTicket=null;note(T("blocked"));}};
  audio.onended=()=>{if(current?.audio===audio){releaseAudio();liveTicket=null;}};
  audio.onplaying=()=>{if(current?.audio===audio && !validTicket(ticket))stop();};
  let started=false;
  try {
    const ready=await CueOutput.route(audio,out.device);
    if(ticket!==serial || current?.audio!==audio)return false;
    if(!ready)throw Error(T("outMissing"));
    if(!await preflight(ticket,signal))return false;
    if(!validTicket(ticket) || current?.audio!==audio)return false;
    try {await audio.play();}catch(e){if(ticket===serial)throw Error(T("blocked"));return false;}
    started=ticket===serial;
    return started;
  } finally {
    if(!started && current?.audio===audio){releaseAudio();liveTicket=null;}
  }
}
function stop() {
  serial++; if(inFlight) inFlight.abort(); inFlight=null;
  releaseAudio(); liveTicket=null;
  if("speechSynthesis" in window) speechSynthesis.cancel();
  $("make").disabled=false;
}
function browserSpeak(text,s,ticket) {
  if(!validTicket(ticket))return;
  if(out.device)throw Error(T("outBrowser"));
  if(!window.speechSynthesis) throw Error(T("noSpeech"));
  const want=/[\u3400-\u9fff]/.test(text)?"zh":"en", all=speechSynthesis.getVoices().filter(v=>v.lang.startsWith(want));
  const voice=all.find(v=>v.localService);
  if(!voice) throw Error(T("noVoice"));
  const utterance=new SpeechSynthesisUtterance(text);utterance.voice=voice;utterance.rate=s.speed;
  utterance.volume=out.volume/100;
  utterance.onstart=()=>{if(ticket===serial && !validTicket(ticket))stop();};
  utterance.onend=()=>{if(ticket===serial)liveTicket=null;};
  utterance.onerror=e=>{if(ticket===serial && !["canceled","interrupted"].includes(e.error))note(T("speakFail"));};
  speechSynthesis.speak(utterance);
}
function paintTakes() {
  $("takes").replaceChildren(...["A","B"].map(slot=>{
    const item=clips[slot],row=node("div","","take"),select=node("button",item?T("use"):T("choose"));
    row.append(node("b",slot),node("span",item?item.label:T("waitTake")));
    select.onclick=()=>{$("track").value=slot;if(item)restore(item.s);note(T("slot",{s:slot}));};
    row.append(select);
    if(item) {
      const mp3=coach(item.s.voice), link=node("a",T(mp3?"clip":"wav"));link.href=item.url;link.download="voice-"+slot+"-"+item.s.voice.replace("/","-")+(mp3?".mp3":".wav");
      const replay=node("button",T("outReplay"));
      replay.onclick=()=>{stop();playMedia(item.url,serial,mp3?item.s.speed:1).catch(e=>note(e.message));};
      row.append(link,replay);
    }
    return row;
  }));
}
async function audioRequest(text,s,frame=null,manual=false) {
  stop(); const ticket=serial, request=inFlight=new AbortController();
  const data={text,...s},slot=$("track").value;
  if(frame)liveTicket={frame,rev:revision};
  else {$("make").disabled=true;$("progress").textContent=T("rendering");}
  try{
    if(frame) {
      if(!validTicket(ticket)){if(manual)note(T("outExpired"));return;}
      if(out.mode==="text")return;
      if(out.volume===0){if(manual)note(T("outMuted"));return;}
      if(out.mode!=="voice")return await playMedia(alertBlob(),ticket,1,request.signal);
    }
    if(s.voice==="browser") {
      if(out.device)throw Error(T("outBrowser"));
      const clip=await api("preview",{...data,voice:"system"},request.signal);
      if(await preflight(ticket,request.signal)){
        browserSpeak(clip.line,s,ticket);
        if(!frame)$("progress").textContent=T("browserDone");
      }
      return;
    }
    const sample=coach(s.voice), res=sample?await window.staticVoice(s.voice,text,request.signal):await api("render",data,request.signal);
    if(!res && frame) {
      if(await preflight(ticket,request.signal))browserSpeak(text,s,ticket);
      return;
    }
    if(!res) throw Error(T("onlyRecorded"));
    const blob=await res.blob();
    if(!validTicket(ticket))return;
    let src=blob;
    if(!frame) {
      const actual=res.headers.get("X-Actual"), win=sample?T("coach_"+s.voice):statusInfo.winVoices[s.voice];
      const label=(win||(s.voice==="system"?T("sysShort"):s.voice+" · "+moodName(actual)))+" · "+s.speed.toFixed(2)+"×";
      if(clips[slot]) URL.revokeObjectURL(clips[slot].url);
      src=URL.createObjectURL(blob);
      clips[slot]={label,s,url:src};paintTakes();
      $("progress").textContent=T("done",{s:slot,l:label});
    }
    await playMedia(src,ticket,sample?s.speed:1,request.signal);
  }catch(e){
    if(ticket!==serial || e.name==="AbortError")return;
    if(!frame)$("progress").textContent=e.message;
    throw e;
  }finally{if(ticket===serial){$("make").disabled=false;inFlight=null;}}
}
function speakLive(x,manual=false){return audioRequest(x.line,{...settings(),mood:x.mood},x,manual);}
bind("make",()=>audioRequest($("script").value,settings()));
bind("stop",()=>{stop();$("progress").textContent=T("stopped");});
bind("pronounce",async()=>{
  const s=settings();if(s.voice==="browser")s.voice="system";
  const r=await api("preview",{...s,text:$("script").value});
  $("progress").textContent=T("reading",{m:moodName(r.actual),l:r.line});
});
bind("sync",async()=>{if(!confirm(T("syncAsk")))return;await api("sync",settings());note(T("synced"));});
function restore(s) {
  if(Array.from($("speaker").options).some(opt=>opt.value===s.voice)) $("speaker").value=s.voice;
  $("speed").value=Math.round((s.speed??1)*100);$("strength").value=Math.round((s.strength??.72)*100);
  $("mood").value=MOOD_NAMES[lang][s.mood]?s.mood:"auto";$("seed").value=s.seed??"";updateVoice();
}
function fitting(info) {
  // Follow the interface language: an English coach should not use a Chinese voice.
  const names=Object.entries(info.winVoices), code=lang==="zh"?"(zh-":"(en-";
  return names.find(([,name])=>name.includes(code))?.[0];
}

/* ---------- start ---------- */
async function init(first=false) {
  const info=await api("status"), prior=settings();
  statusInfo=info; $("webOnly").hidden=!info.web; $("tryLol").hidden=!!info.web;
  const count=Object.keys(info.winVoices).length;
  $("checkVoice").textContent=info.web?"":count?T("voicesFound",{n:count}):T("voicesNone");
  $("checkEngine").textContent=info.web?"":T("refs",{n:info.voices.length})+" · "+(info.engine?T("engineOn"):T("engineOff"))+" · "+(info.model?T("model",{m:info.model}):T("rules"));
  keys=keys||load("keys",info.keys);paintKeys();
  $("version").textContent="v"+info.version;
  $("refresh").textContent=info.web?T("stWeb"):info.connected?T("stBridge"):info.engine?T("stEngine"):T("stLocal");
  if(info.banner) document.body.classList.add("art");
  $("recap").hidden=!info.bridge;$("aiReview").hidden=!info.model;
  const options=[...info.voices.map(id=>{const [a,b]=id.split("/");return new Option(T("actorName",{a,b}),id);}),
    ...Object.entries(info.winVoices).map(([id,name])=>new Option(name+" · WAV",id))];
  if(info.windows) options.push(new Option(T("sysVoice"),"system"));
  options.push(...(info.coaches||[]).map(id=>new Option(T("coach_"+id),id)), new Option(T("browserVoice"),"browser"));
  $("coaches").hidden=!info.coaches;
  $("coaches").lastElementChild.replaceChildren(...(info.coaches||[]).map(id=>{
    const b=node("button","▶ "+T("coach_"+id)); b.value=id;
    b.onclick=()=>{$("speaker").value=id;updateVoice();save("options",settings());if(line)speakLive(line,true).catch(err=>note(err.message));};
    return b;
  }));
  $("speaker").replaceChildren(...options); $("liveSpeaker").replaceChildren(...options.map(o=>o.cloneNode(true)));
  const saved=load("options",null), wanted=first?saved||{voice:info.coaches?.[0]}:prior, match_=fitting(info);
  if(match_ && (!wanted.voice || (info.winVoices[wanted.voice] && !first))) wanted.voice=match_;
  if(!info.engine && wanted.voice?.includes("/") && match_) wanted.voice=match_;
  restore(wanted); $("pace").value=load("pace","normal");
  if(first) {
    const before=load("mode",null);
    mode=info.web?"demo":info.connected?"bridge":info.feed?"feed":before==="lol"?"lol":"demo";
    await fill(await api("sample"));
  }
  paintTakes();paintHabit();paintMatches();restart();window.paintPrep?.();
}
bind("guide",()=>$("start").showModal());
bind("closeGuide",()=>$("start").close());
bind("tryLol",()=>{$("start").close();go("live");choose("lol");});
bind("refresh",async()=>{await init();note(T("refreshed"));});
document.addEventListener("keydown",e=>{
  if(e.key==="Escape")stop();
  if(tab==="voice"&&!$("audioOut").open&&e.ctrlKey&&e.key==="Enter")$("make").click();
});
translate();
init(true).catch(e=>note(e.message));
