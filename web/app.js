"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector("meta[name=session]").content;
const titles = {auto:"自动", natural:"参考原声", calm:"平静", gentle:"温柔", sweet:"甜美", playful:"俏皮", happy:"高兴", excited:"激动", proud:"自信", tease:"调侃", urgent:"焦急", angry:"生气", sad:"伤心", system:"系统语音"};
const fields = ["champ","result","kda","kp","rich_deaths","short_lives"];
let statusInfo, keys, step=0, paused=false, tab="live", revision=0, line=null;
let report, timer, running=false, autoplay=false, current=null, inFlight=null, serial=0;
const clips={}, logs=[];
function node(tag,text) {
  const elem = document.createElement(tag);
  elem.textContent = text;
  return elem;
}
function note(text) {
  clearTimeout(timer);
  $("toast").hidden=false;
  $("toast").textContent=text;
  timer=setTimeout(()=>$("toast").hidden=true, 4500);
}
async function api(name, body={}, signal) {
  const response = await fetch("/api/"+name, {method:"POST",signal,headers:{"X-Studio":token,"Content-Type":"application/json"},body:JSON.stringify(body)});
  if (!response.ok) throw Error((await response.json()).error || "请刷新页面");
  return name==="render" ? response : response.json();
}
function bind(id, action) {
  $(id).onclick=async()=>{
    try { await action(); }
    catch (err) { if(err.name!=="AbortError") note(err.message); }
  };
}
function load(key, fallback) {
  try {return JSON.parse(localStorage.getItem("gameVoice."+key)) || fallback;}
  catch {return fallback;}
}
function save(key, val) {try {localStorage.setItem("gameVoice."+key,JSON.stringify(val));}catch {note("浏览器未允许记住本机设置");}}
function go(id) {
  if (tab!==id) stop();
  tab=id;
  document.querySelectorAll("main>section").forEach(el=>el.hidden=el.id!==id);
  document.querySelectorAll("nav button").forEach(el=>el.classList.toggle("on",el.dataset.tab===id));
  if(id==="live") tick();
  window.scrollTo(0,0);
}
document.querySelectorAll("nav button").forEach(el=>el.onclick=()=>go(el.dataset.tab));
function sendToStudio(text,tone) {
  if (!text) return;
  if ($("script").dataset.dirty && !confirm("用这句话替换当前编辑的台词？已合成的 A/B 录音会保留。")) return;
  $("script").value=text;
  delete $("script").dataset.dirty;
  $("mood").value=titles[tone]?tone:"auto";
  $("progress").textContent="已带入台词，可编辑后再合成。";
  updateVoice();
  go("voice");
}
function paintKeys(edit=false) {
  $("caps").replaceChildren();
  const names=["技能 1","技能 2","技能 3","大招","召唤 1","召唤 2"];
  Object.keys(statusInfo.keys).forEach((slot,i)=>{
    const label=node("label",names[i]), box=node("input","");
    box.id="key"+slot; box.value=keys[slot]; box.maxLength=1; box.readOnly=!edit;
    box.onfocus=()=>box.select(); label.prepend(box); $("caps").append(label);
  });
  $("keyTools").hidden=!edit;
  $("editKeys").textContent=edit?"取消":"自定义";
}
bind("editKeys",()=>paintKeys($("keyTools").hidden));
function useKeys(next) {
  keys=next; save("keys",keys); paintKeys(); restart();
  note("已更新工作台显示与朗读键位，游戏和原副屏设置不变");
}
bind("reset",()=>useKeys({...statusInfo.keys}));
bind("saveKeys",()=>{
  const next=Object.fromEntries(Object.keys(statusInfo.keys).map(k=>[k,$("key"+k).value.toUpperCase()]));
  if(new Set(Object.values(next)).size!==6 || Object.values(next).some(v=>!/^[A-Z0-9]$/.test(v))) throw Error("请输入六个不同的字母或数字键");
  useKeys(next);
});
function record(x) {
  if(logs[0]?.line===x.line || !x.playing) return;
  logs.unshift(x); logs.splice(4);
  $("history").replaceChildren(...logs.map(item=>{
    const div=node("div",""), copy=node("button","配音 ↗");
    div.className="history";
    copy.onclick=()=>sendToStudio(item.line,item.mood);
    div.append(node("time",item.clock),node("p",item.line),copy);return div;
  }));
}
function display(x) {
  line=x;
  $("call").textContent=x.line; $("why").textContent=x.why;
  $("source").textContent=x.source; $("clock").textContent=x.clock;
  for (const k of ["level","hp","allies","enemies"]) $(k).textContent=x[k]==null?"—":x[k]+(k==="hp"?"%":"");
  $("copyCall").disabled=!x.playing;
  $("keyHint").textContent=x.customized?"已将副屏键位转换成当前工作台设置。原副屏播报仍用原设置。":"技能与召唤师技能按上方键位显示。这里不会修改游戏设置。";
  if($("mode").value==="bridge") $("liveNote").textContent="仅显示本机副屏已提供的建议。实战播报由原副屏控制，当前"+(x.external_voice?"开启":"关闭")+"。";
  record(x);
  if(autoplay && x.announce && tab==="live" && !paused) speakLive(x).catch(err=>{autoplay=false;autoLabel();note(err.message);});
}
async function tick(ai=false) {
  if (running || !statusInfo || tab!=="live") return;
  const rev=revision, mode=$("mode").value;
  running=true; $("ask").disabled=true;
  try {
    const x=await api("live",{mode,step,keys,ai});
    if(rev!==revision || tab!=="live") return;
    display(x);
    if(ai) {paused=mode==="demo";$("pause").textContent=paused?"继续演示":"暂停演示";}
  } catch(e) {
    if(rev!==revision) return;
    if(ai){note(e.message);return;}
    display({source:"等待连接",clock:"--:--",line:"暂时没有可用的局面",why:e.message});
  } finally { running=false; $("ask").disabled=false; }
}
function autoLabel() {
  $("auto").textContent=autoplay?"关闭播报":"开启播报";
  $("auto").setAttribute("aria-pressed",String(autoplay));
}
function restart() {
  $("pitchNote").textContent=$("mode").value==="bridge"?"实战声音由已连接的副屏控制。":$("mode").value==="feed"?"使用本机数据。点「开启播报」听教练的提醒。":"点「开启播报」听模拟对局。实战需要另接游戏数据。";
  revision++;step=0;paused=false;logs.length=0;autoplay=false;stop();autoLabel();
  const demo=$("mode").value==="demo", bridge=$("mode").value==="bridge";
  $("pause").hidden=$("advance").hidden=!demo; $("pause").textContent="暂停演示";
  $("hotkeys").hidden=$("external").hidden=!bridge; $("auto").hidden=bridge;
  updateVoice();
  $("ask").hidden=bridge || !statusInfo.model;
  $("liveNote").textContent=demo?"演示使用虚构数据，每 8 秒切换一幕。未连接真实游戏。":"仅使用当前来源提供的局面。";
  $("history").replaceChildren(node("p","等待第一条提示"));
  tick();
}
$("mode").onchange=restart;
bind("openVoice",()=>go("voice"));
$("liveSpeaker").onchange=()=>{
  stop(); $("speaker").value=$("liveSpeaker").value;
  updateVoice();save("options",settings());
};
bind("pause",()=>{paused=!paused;$("pause").textContent=paused?"继续演示":"暂停演示";if(paused)stop();});
bind("advance",()=>{step=(Math.floor(step/8)+1)*8;tick();});
bind("copyCall",()=>sendToStudio(line?.line,line?.mood));
bind("auto",async()=>{autoplay=!autoplay;autoLabel();if(!autoplay)stop();else if(line?.playing){try {await speakLive(line);} catch(e){autoplay=false;autoLabel();throw e;}}});
bind("ask",()=>tick(true));
setInterval(()=>{
  if(tab!=="live"||running||!statusInfo)return;
  if($("mode").value==="demo"){if(paused)return;step=(step+1)%99999;}
  tick();
},1000);

const match=()=>Object.fromEntries(fields.map(id=>[id,$(id).value]));
function showReview(value) {
  report=value; $("provider").textContent=value.source;
  $("report").replaceChildren();
  for(const [key,title] of [["good","本局观察"],["fix","值得回看"],["drill","下局练习"],["voice","角色口播"]]) $("report").append(node("small",title),node("p",value[key]));
  $("copyReview").disabled=$("download").disabled=false;
}
function invalidate(){
  report=null; $("report").textContent="数据已修改，请重新生成复盘。";$("provider").textContent="";
  $("copyReview").disabled=$("download").disabled=true;
}
fields.forEach(id=>$(id).oninput=invalidate);
async function analyze(ai=false) {
  const input=match();$("aiReview").disabled=true;
  try{
    const result=await api("review",{match:input,keys,ai});
    if(JSON.stringify(input)===JSON.stringify(match()))showReview(result);
  }finally{$("aiReview").disabled=false;}
}
async function fill(row,review) {
  fields.forEach(id=>$(id).value=row[id]??"");
  invalidate();
  if(review)showReview(review);else await analyze();
}
bind("analyze",()=>analyze());bind("aiReview",()=>analyze(true));
bind("sample",async()=>fill(await api("sample")));
bind("recap",async()=>{const r=await api("recap",{keys});await fill(r.match,r.review);});
bind("import",()=>$("file").click());
$("file").onchange=async()=>{
  try {
    const f=$("file").files[0];if(!f)return;
    if(f.size>800000)throw Error("文件过大，请选择单局报告");
    await fill(await api("import",{raw:await f.text()}));
  } catch(e){note(e.message);} finally{$("file").value="";}
};
bind("copyReview",()=>sendToStudio(report.voice,report.mood));
bind("download",()=>{
  const url=URL.createObjectURL(new Blob([JSON.stringify({facts:match(),review:report},null,2)],{type:"application/json"}));
  const a=node("a","");a.href=url;a.download="match-review.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);
});

for(const [key,title] of Object.entries(titles)) if(key!=="system") $("mood").add(new Option(title,key));
function settings(){
  return {voice:$("speaker").value, mood:$("mood").value, speed:Number($("speed").value)/100,strength:Number($("strength").value)/100,
    seed:$("seed").value===""?null:Number($("seed").value)};
}
function updateVoice() {
  const s=settings(), sys=s.voice==="system"||!!statusInfo?.winVoices[s.voice], browser=s.voice==="browser";
  const bridge=$("mode").value==="bridge";
  $("liveSpeaker").value=s.voice;
  $("quickVoice").hidden=bridge;
  $("voiceSummary").textContent=bridge?"实战播报由原副屏控制。局外可在配音台试听，确认后再把声音应用到教练。":
    "语速 "+s.speed.toFixed(2)+" ×　·　"+(browser?"仅本机试听":sys?"依赖已安装的系统语言包":"自动匹配语气　·　强度 "+Math.round(s.strength*100)+"%");
  $("length").textContent=$("script").value.length+" / 600";
  $("speedLabel").textContent=s.speed.toFixed(2)+" ×";$("strengthLabel").textContent=Math.round(s.strength*100)+"%";
  $("mood").disabled=$("strength").disabled=sys||browser;
  $("seedLine").hidden=sys||browser; $("sync").hidden=sys||browser||!statusInfo?.bridge;
  $("soundNote").textContent=browser?"仅使用浏览器标记为本地的语音。可试听，无法导出 WAV。":sys?"通过 Windows 离线语音包生成 WAV。中文需要安装中文语音。":"只把台词和音色参数交给本机语音服务。它可能保留合成日志。缺少情绪参考时会换用相近语气或原声。";
  $("make").textContent=browser?"浏览器试听":"合成并试听";
  $("engine").textContent=browser?"BROWSER":sys?"WINDOWS":statusInfo?.engine?"IndexTTS 在线":"IndexTTS 待连接";
}
$("script").oninput=()=>{$("script").dataset.dirty="yes";updateVoice();};
for(const id of ["speaker","speed","strength","mood","seed"]) $(id).oninput=()=>{updateVoice();save("options",settings());};
function stop() {
  serial++; if(inFlight) inFlight.abort(); inFlight=null;
  if(current)current.pause();current=null;
  if("speechSynthesis" in window) speechSynthesis.cancel();
  for(const take of Object.values(clips)) take.audio.pause();
  $("make").disabled=false;
}
function browserSpeak(text,s) {
  if(!window.speechSynthesis) throw Error("浏览器不支持朗读");
  const lang=/[\u3400-\u9fff]/.test(text)?"zh":"en";
  const voice=speechSynthesis.getVoices().find(v=>v.localService && v.lang.startsWith(lang));
  if(!voice) throw Error("缺少对应语言的本机语音，请在配音页选择其他音源");
  const utterance=new SpeechSynthesisUtterance(text);utterance.voice=voice;utterance.rate=s.speed;
  utterance.onerror=e=>{if(!["canceled","interrupted"].includes(e.error))note("本机朗读失败");};
  speechSynthesis.speak(utterance);
}
function paintTakes() {
  $("takes").replaceChildren();
  for(const slot of ["A","B"]) {
    const item=clips[slot],row=node("div","");row.className="take";
    row.append(node("b",slot),node("span",item?item.label:"等待录音"));
    const select=node("button",item?"载入设置":"选为录音位");
    select.onclick=()=>{$("track").value=slot;if(item)restore(item.s);note("当前录音位置 "+slot);};
    row.append(select);
    if(item) {
      const download=node("a","下载 WAV");download.href=item.url;download.download="voice-"+slot+"-"+item.s.voice.replace("/","-")+".wav";
      row.append(download,item.audio);
    }
    $("takes").append(row);
  }
}
async function audioRequest(text,s,live=false) {
  stop(); const ticket=serial;
  inFlight=new AbortController();
  const data={text,...s},slot=$("track").value;
  if(!live){$("make").disabled=true;$("progress").textContent="正在本机合成…";}
  try{
    if(s.voice==="browser") {
      const clip=await api("preview",{...data,voice:"system"},inFlight.signal);
      if(ticket===serial){browserSpeak(clip.line,s);if(!live)$("progress").textContent="使用浏览器本地语音试听";}
      return;
    }
    const res=await api("render",data,inFlight.signal),blob=await res.blob();
    if(ticket!==serial)return;
    const url=URL.createObjectURL(blob), audio=new Audio(url);
    current=audio;
    if(live){audio.onended=()=>URL.revokeObjectURL(url);audio.onpause=audio.onended;}
    else {
      const actual=res.headers.get("X-Actual");
      const label=statusInfo.winVoices[s.voice]?statusInfo.winVoices[s.voice]+" · "+s.speed.toFixed(2)+"×":(s.voice==="system"?"系统语音":s.voice+" · "+(titles[actual]||actual))+" · "+s.speed.toFixed(2)+"×";
      if(clips[slot]) URL.revokeObjectURL(clips[slot].url);
      audio.controls=true;
      audio.onplay=()=>{for(const take of Object.values(clips))if(take.audio!==audio)take.audio.pause();};
      clips[slot]={label,s,url,audio};paintTakes();
      $("progress").textContent="方案 "+slot+" 已完成　"+label;
    }
    await audio.play().catch(()=>note(live?"浏览器阻止了自动播放，请手动开启播报":"请点击录音下方的播放按钮"));
  }catch(e){
    if(e.name==="AbortError")return;
    if(!live)$("progress").textContent=e.message;
    throw e;
  }finally{if(ticket===serial){$("make").disabled=false;inFlight=null;}}
}
function speakLive(x){return audioRequest(x.line,{...settings(),mood:x.mood},true);}
bind("make",()=>audioRequest($("script").value,settings()));
bind("stop",()=>{stop();$("progress").textContent="已停止试听。已提交的合成可能仍在本机完成。";});
bind("pronounce",async()=>{
  const s=settings();if(s.voice==="browser")s.voice="system";
  const r=await api("preview",{...s,text:$("script").value});
  $("progress").textContent="读音预览 · "+titles[r.actual]+"　"+r.line;
});
bind("sync",async()=>{
  if(!confirm("将当前角色、参考音、语速和情绪强度保存到本机副屏？游戏键位保持原样。"))return;
  await api("sync",settings());note("教练已确认应用");
});
function restore(s) {
  if(Array.from($("speaker").options).some(opt=>opt.value===s.voice)) $("speaker").value=s.voice;
  $("speed").value=Math.round((s.speed??1)*100);$("strength").value=Math.round((s.strength??.72)*100);
  $("mood").value=titles[s.mood]?s.mood:"auto";$("seed").value=s.seed??"";updateVoice();
}
async function init(first=false) {
  const info=await api("status"), prior=settings(), mode=$("mode").value;
  statusInfo=info;
  const count=Object.keys(info.winVoices).length;
  $("checkVoice").textContent=count?"已找到 "+count+" 个 Windows 中文语音，可直接合成 WAV。":info.windows?"未找到新版中文语音。可先用系统语音测试英文 Your team is ready.":"可使用浏览器本地语音试听，导出 WAV 需要角色服务。";
  $("checkEngine").textContent="角色参考音 "+info.voices.length+" 份　·　"+(info.engine?"IndexTTS 在线":info.voices.length?"IndexTTS 未连接":"未配置声库")+"　·　"+(info.model?"已指定 "+info.model:"使用内置规则");
  keys=keys||load("keys",info.keys);paintKeys();
  $("version").textContent="v"+info.version;
  $("refresh").textContent=info.connected?"副屏在线":info.engine?"语音在线":"本机模式";
  $("mode").replaceChildren(new Option("模拟对局","demo"));
  if(info.feed)$("mode").add(new Option("实时数据","feed"));
  if(info.bridge)$("mode").add(new Option("本机副屏","bridge"));
  $("mode").value=first?(info.connected?"bridge":info.feed?"feed":"demo"):mode;
  $("recap").hidden=!info.bridge;$("aiReview").hidden=!info.model;
  $("speaker").replaceChildren();
  for(const id of info.voices)$("speaker").add(new Option(id.replace("/","  ·  参考 "),id));
  for(const [id,name] of Object.entries(info.winVoices))$("speaker").add(new Option(name+" · WAV",id));
  if(info.windows)$("speaker").add(new Option("系统离线语音 · WAV","system"));
  $("speaker").add(new Option("浏览器本机语音 · 仅试听","browser"));
  $("liveSpeaker").replaceChildren(...Array.from($("speaker").options,o=>o.cloneNode(true)));
  if(!info.engine && Object.keys(info.winVoices).length)$("speaker").value=Object.keys(info.winVoices)[0];
  restore(first?load("options",{}):prior);
  paintTakes();if(first)await fill(await api("sample"));restart();
}
bind("guide",()=>$("start").showModal());
bind("closeGuide",()=>$("start").close());
bind("tryVoice",()=>{$("start").close();go("voice");$("make").focus();});
bind("refresh",async()=>{await init();note("服务状态已刷新");});
document.addEventListener("keydown",e=>{
  if(e.key==="Escape")stop();
  if(tab==="voice"&&e.ctrlKey&&e.key==="Enter")$("make").click();
});
init(true).catch(e=>note(e.message));
