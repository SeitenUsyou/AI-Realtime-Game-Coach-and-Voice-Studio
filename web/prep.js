"use strict";
// "Prepare a voice" card: install the optional tool, clean one file, listen, save clips as a character.
let prepState={phase:"idle"}, prepFile=null, prepPick=0, prepSince={}, prepTimer, prepSound=null;
const clock = s => Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0");

function prepShow(state) {
  prepState=state;
  const busy=["installing","working","sending"].includes(state.phase), done=state.phase==="done";
  $("prepSetup").hidden=busy||state.installed; $("prepForm").hidden=busy||!state.installed; $("prepWork").hidden=!busy;
  $("prepResult").hidden=!done; $("prepError").hidden=!state.error; $("prepError").textContent=state.error||"";
  $("prepTag").textContent=busy?"":done?T("prepSec",{n:Math.round(state.seconds)}):"";
  $("prepGo").disabled=!prepFile; $("prepName").textContent=prepFile?prepFile.name:T("prepNone");
  if(busy) {
    const step=state.phase==="sending"?"upload":state.step, share=state.total?Math.min(1,state.done/state.total):null;
    if(prepSince.step!==step) prepSince={step,at:Date.now(),share:share||0};
    let text=T("prep_"+step);
    if(share!==null) {
      text+=" "+Math.floor(share*100)+"%"; $("prepBar").value=share*100;
      const spent=(Date.now()-prepSince.at)/1000, gone=share-prepSince.share;
      if(spent>8 && gone>.01 && share<1) {const left=spent/gone*(1-share);text+=left<60?T("prepSoon"):T("prepLeft",{n:Math.round(left/60)});}
    } else $("prepBar").removeAttribute("value");
    if(state.gpu===false) text+=lang==="zh"?"。"+T("prepSlow"):". "+T("prepSlow");
    $("prepText").textContent=text;
  }
  if(done) paintClips();
}
async function prepPoll() {
  clearTimeout(prepTimer);
  const before=prepState.phase, state=await api("prep-state");
  if(prepState.phase==="sending") return;
  prepShow(state);
  if(["installing","working"].includes(state.phase)) prepTimer=setTimeout(()=>prepPoll().catch(()=>{prepTimer=setTimeout(prepPoll,3000);}),1000);
  else if(before==="installing" && state.installed) note(T("prepReady"));
}
function paintPrep() {
  const web=!!statusInfo.web;
  $("prepDemo").hidden=!web; $("prepParts").replaceChildren(...T("prepParts").split("|").map(x=>node("li",x)));
  const slot=$("prepSlot").value||"A";
  $("prepSlot").replaceChildren(...["A","B","C"].map(s=>new Option(T("slotRef",{s}),s)),
    ...Object.entries(MOOD_NAMES[lang]).filter(([k])=>!["auto","natural","system"].includes(k)).map(([k,m])=>new Option(T("slotMood",{m}),k)));
  $("prepSlot").value=slot;
  if(!web) prepPoll().catch(()=>{});
}
function prepPlay(blobOrUrl) {
  stop(); prepSound?.pause();
  const own=typeof blobOrUrl!=="string", url=own?URL.createObjectURL(blobOrUrl):blobOrUrl, audio=prepSound=current=new Audio(url);
  if(own) audio.onended=audio.onpause=()=>URL.revokeObjectURL(url);
  return audio.play().catch(()=>note(T("blocked")));
}
async function prepBlob(name,body) {return (await api(name,body)).blob();}
function paintClips() {
  const clips=prepState.clips;
  if(!clips.some(c=>c.id===prepPick)) prepPick=0;
  $("prepFound").textContent=T("prepFound",{n:clips.length})+(prepState.cropped?" "+T("prepLong"):"");
  $("prepClips").replaceChildren(...clips.map(c=>{
    const row=node("div","","clip"+(c.id===prepPick?" on":"")), after=node("button",T("prepAfter")), before=node("button",T("prepBefore")), pick=node("button",T(c.id===prepPick?"prepChosen":"prepUse"));
    after.onclick=()=>prepBlob("prep-clip",{id:c.id}).then(prepPlay).catch(e=>note(e.message));
    before.onclick=()=>prepBlob("prep-clip",{id:c.id,original:true}).then(prepPlay).catch(e=>note(e.message));
    pick.onclick=()=>{prepPick=c.id;$("prepSaved").textContent="";paintClips();};
    row.append(node("time",clock(c.at)),node("span",T("prepSec",{n:c.seconds})+" · "+T(c.removed>0?"prepLoud":c.removed>-15?"prepSome":"prepQuiet")),after,before,pick);
    return row;
  }));
  $("prepSave").hidden=!prepPick;
}
function prepChoose(file) {if(file){prepFile=file;$("prepName").textContent=file.name;$("prepGo").disabled=false;$("prepError").hidden=true;}}
function prepSend(file) {
  // XMLHttpRequest, because fetch cannot report how much of a large video has been handed over.
  return new Promise((resolve,reject)=>{
    const request=new XMLHttpRequest(); prepSend.request=request;
    request.open("POST","/api/material");
    for(const [k,v] of Object.entries({"X-Studio":token,"X-Lang":lang,"Content-Type":"application/octet-stream"})) request.setRequestHeader(k,v);
    request.upload.onprogress=e=>prepShow({...prepState,phase:"sending",done:e.loaded,total:e.total});
    request.onload=()=>{if(request.status===200)resolve();else{let text;try{text=JSON.parse(request.responseText).error;}catch{}reject(Error(text||T("refresh")));}};
    request.onerror=()=>reject(Error(T("refresh"))); request.onabort=()=>reject(new DOMException("","AbortError"));
    request.send(file);
  });
}
bind("toPrep",()=>$("prep").scrollIntoView({behavior:"smooth"}));
bind("prepInstall",async()=>{await api("prep-install");await prepPoll();});
bind("prepPick",()=>$("prepFile").click());
$("prepFile").onchange=()=>{prepChoose($("prepFile").files[0]);$("prepFile").value="";};
$("prep").ondragover=e=>{if(!$("prepForm").hidden)e.preventDefault();};
$("prep").ondrop=e=>{if(!$("prepForm").hidden){e.preventDefault();prepChoose(e.dataTransfer.files[0]);}};
bind("prepGo",async()=>{
  if(prepState.phase==="done" && !confirm(T("prepAgain"))) return;
  const installed=prepState.installed; prepPick=0;
  try {
    prepShow({phase:"sending",installed,done:0,total:prepFile.size});
    await prepSend(prepFile);
    await api("prep-start",{from:$("prepFrom").value,to:$("prepTo").value,music:$("prepMusic").checked,echo:$("prepEcho").checked});
    prepState={phase:"working",installed};
    await prepPoll();
  } catch(e) {prepShow({phase:"idle",installed,error:e.name==="AbortError"?undefined:e.message});}
});
bind("prepStop",async()=>{
  if(prepState.phase==="sending") return prepSend.request.abort();
  await api("prep-stop"); note(T("prepStopped"));
});
bind("prepKeep",async()=>{
  const body={id:prepPick,name:$("prepWho").value,slot:$("prepSlot").value};
  let kept=await api("prep-save",body);
  if(kept.exists) {if(!confirm(T("prepExists",{s:body.slot})))return;kept=await api("prep-save",{...body,replace:true});}
  await init();
  if(kept.voice) {$("speaker").value=kept.voice;updateVoice();save("options",settings());}
  $("prepSaved").textContent=[T("prepSaved",{f:kept.file}),kept.voice?T("prepUseUp"):"",statusInfo.engine?"":T("prepEngine")].join(lang==="zh"?"":" ");
});
bind("prepAll",async()=>{
  const url=URL.createObjectURL(await prepBlob("prep-voice")), a=node("a");
  a.href=url;a.download="voice.wav";a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
});
bind("prepClear",async()=>{await api("prep-clear");prepFile=null;await prepPoll();});
bind("prepHearBefore",()=>prepPlay(`voice/material-${lang}-before.mp3`));
bind("prepHearAfter",()=>prepPlay(`voice/material-${lang}-after.mp3`));
if(statusInfo) paintPrep();  // the page can be ready before this file arrives
