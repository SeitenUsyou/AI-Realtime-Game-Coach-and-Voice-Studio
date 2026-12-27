"use strict";
// Two panels beside the spoken cue: what the gold in hand buys, and the detailed notes with their history.
(() => {
  let catalog=null, champ="", book=null, held=null, shopKey="", plan=false;
  const row = (tag, name, ...children) => {const el=node(tag,"",name);el.append(...children);return el;};
  const goals = () => load("plans",{})[champ] || [];
  function setGoals(list) {const plans=load("plans",{});if(list.length)plans[champ]=list;else delete plans[champ];save("plans",plans);shopKey="";paintPlan();}

  /* ---------- what can I buy ---------- */
  function paintShop(x) {
    const live=mode==="lol", shown=x.playing && (live || mode==="demo") && !!x.map; $("shop").hidden=!shown;
    if(!shown) return;
    if(live && champ!==x.champ) {champ=x.champ;shopKey="";paintPlan();}
    const s=x.shop, key=JSON.stringify([s,lang,live,catalog?.version,goals()]);
    if(key===shopKey) return;
    shopKey=key;
    $("shopEdit").hidden=!live; $("shopPlan").hidden=!live||!plan; $("shopEdit").textContent=plan?T("shopClose"):T("shopEdit");
    $("shopTitle").textContent=T(s?.when==="dead_only"?"shopDead":"shopNow");
    const line=$("shopLine");
    if(live && !catalog?.version) return line.replaceChildren(node("p",T("shopNoList")));
    if(live && !goals().length) return line.replaceChildren(node("p",T("shopNoGoal")));
    if(!s) return line.replaceChildren(node("p",T("shopNoMode")));
    const next=s.next, text=s.done ? T("shopDone") : !next ? T("shopLeft",{g:s.left}) : next.full ? T("shopFull",{n:next.name})
      : (s.buy.length?T("shopLeft",{g:s.left})+" ":"")+T("shopLack",{n:next.name,g:next.lack});
    line.replaceChildren(row("div","buys",...s.buy.map(b=>row("span",b.part?"part":"",node("b",b.name),node("i",b.cost)))), node("p",text));
    line.firstChild.hidden=!s.buy.length;
  }
  function paintPlan() {
    if(!catalog) return;
    const map=line?.map||"11", all=catalog.goals[map]||[], chosen=goals(), names=Object.fromEntries(Object.values(catalog.goals).flat().map(i=>[i.id,i.name]));
    $("goals").replaceChildren(...chosen.map((id,i)=>{
      const chip=node("button",`${i+1}. ${names[id]||id}  ×`); chip.setAttribute("aria-label",T("goalRemove",{n:names[id]||id}));
      chip.onclick=()=>setGoals(chosen.filter((_,at)=>at!==i)); return chip;
    }));
    $("goalAdd").replaceChildren(new Option(T("goalAdd"),""),...all.map(i=>new Option(`${i.name} · ${i.cost}`,i.id)));
    $("goalAdd").disabled=!all.length||chosen.length>=6;
    $("priceGet").textContent=catalog.version?T("priceUpdate"):T("priceGet");
    $("priceNote").textContent=T("priceNote")+(catalog.version?" "+T("priceHave",{v:catalog.version}):"");
  }
  $("goalAdd").onchange=()=>{const id=$("goalAdd").value;if(id)setGoals([...goals(),id]);};
  bind("shopEdit",()=>{plan=!plan;shopKey="";paintPlan();if(line)paintShop(line);});
  bind("priceGet",async()=>{
    const button=$("priceGet");button.disabled=true;button.textContent=T("priceBusy");
    try{catalog=await api("items-get");shopKey="";note(T("priceDone",{v:catalog.version}));}finally{button.disabled=false;paintPlan();}
  });

  /* ---------- detailed notes ---------- */
  function noteBody(n) {
    const box=node("div","","note");
    for(const p of n.parts) box.append(node("small",p.title),...p.lines.map(t=>node("p",t)));
    if(n.ai.length) {
      const ai=node("div","","ai");ai.append(node("em",T("noteAi")));
      for(const p of n.ai) ai.append(node("small",p.title),...p.lines.map(t=>node("p",t)));
      box.append(ai);
    }
    return box;
  }
  function collect(x) {
    const b=x.book; if(!b||!x.playing) return;
    const fresh=book?.match!==b.match; if(fresh) {book={match:b.match,rev:0,notes:[]};held=null;}
    if(!b.notes.length) {if(fresh)paintNotes();return;}
    for(const n of b.notes) {const at=book.notes.findIndex(o=>o.id===n.id);if(at<0)book.notes.push(n);else book.notes[at]=n;}
    book.rev=b.rev;
    if(mode==="lol") {
      const books=load("books",[]), old=books.find(o=>o.match===b.match), list=(old?.notes||[]).filter(o=>!book.notes.some(n=>n.id===o.id));
      save("books",[{match:b.match,at:old?.at||Date.now(),champ:x.champ,notes:[...list,...book.notes].sort((p,q)=>p.id-q.id)},...books.filter(o=>o!==old)].slice(0,20));
      paintBooks();
    }
    paintNotes();
  }
  function paintNotes() {
    const on=load("notesOn",true), all=book?.notes||[], at=held==null?all.length-1:all.findIndex(n=>n.id===held), n=all[at];
    $("notesOn").checked=on; $("notesAi").checked=load("notesAi",true); $("notesAiLine").hidden=!statusInfo?.model||!on;
    $("notePrev").disabled=at<=0; $("noteNext").disabled=at<0||at>=all.length-1;
    $("noteHold").disabled=!n; $("noteHold").textContent=held==null?T("noteHold"):T("noteLatest"); $("noteHold").setAttribute("aria-pressed",String(held!=null));
    $("noteWhen").textContent=n?`${n.clock} · ${n.why}`:"";
    const later=held==null?0:all.length-1-at; $("noteLater").hidden=!later; $("noteLater").textContent=T("noteLater",{n:later});
    $("noteText").replaceChildren(n&&on?noteBody(n):node("p",T(on?"noteEmpty":"noteOff"),"muted"));
  }
  const move = by => () => {const all=book?.notes||[], at=held==null?all.length-1:all.findIndex(n=>n.id===held);const n=all[at+by];if(n){held=n.id;paintNotes();}};
  bind("notePrev",move(-1)); bind("noteNext",move(1));
  bind("noteHold",()=>{held=held==null?book?.notes.at(-1)?.id??null:null;paintNotes();});
  $("notesOn").onchange=()=>{save("notesOn",$("notesOn").checked);paintNotes();};
  $("notesAi").onchange=()=>save("notesAi",$("notesAi").checked);
  function paintBooks() {
    const books=load("books",[]); $("booksCard").hidden=!books.length;
    if($("review").hidden===false && $("books").querySelector("details[open]")) return;
    $("books").replaceChildren(...books.map(b=>{
      const box=node("details","","book"), title=node("summary",new Date(b.at).toLocaleString(lang==="zh"?"zh-CN":"en",{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"})+" · "+b.champ+" · "+T("bookCount",{n:b.notes.length}));
      box.append(title);
      box.ontoggle=()=>{if(box.open&&box.children.length===1) for(const n of b.notes) box.append(node("h3",`${n.clock} · ${n.why}`),noteBody(n));};
      return box;
    }));
  }
  bind("clearBooks",()=>{if(confirm(T("booksAsk"))){save("books",[]);$("books").replaceChildren();paintBooks();}});
  bind("exportBooks",()=>saveFile("notes.json",load("books",[])));

  /* ---------- hooks used by app.js ---------- */
  window.beside = {
    ask: () => ({goals:mode==="lol"?goals():undefined, notes:load("notesOn",true), deep:load("notesAi",true), match:book?.match, since:book?.rev}),
    show: x => {paintShop(x);collect(x);},
    async reset() {
      book=null;held=null;shopKey="";$("shop").hidden=true;paintNotes();paintBooks();
      if(!statusInfo.web) {catalog=await api("items");paintPlan();}
    },
  };
})();
