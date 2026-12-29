"use strict";
// Run with node tests/output.js. No sound device, microphone or network is opened.
const assert = require("node:assert/strict");
const {settings, route, concrete, same, deadline, blip} = require("../web/output.js");
async function check() {
  assert.deepEqual(settings(null),{mode:"voice",device:"",volume:75});
  assert.deepEqual(settings({mode:"pip",volume:-1,device:"speaker-two"}),{mode:"pip",volume:0,device:"speaker-two"});
  assert.equal(settings({volume:400}).volume,100);
  assert.equal(settings({volume:0}).volume,0);
  assert.equal(settings({mode:"invalid"}).mode,"voice");
  for (const id of [null,{},1,"default","communications",""])assert.equal(concrete(id),false);
  assert.equal(await route({},""),true);
  assert.equal(await route({},"unavailable"),false);
  let calls=[];
  const fake={sinkId:"",setSinkId(id){calls.push(id);this.sinkId=id;}};
  assert.equal(await route(fake,"usb"),true);
  assert.equal(await route({setSinkId(){throw Error();}},"usb"),false);
  assert.equal(await route({setSinkId(){},sinkId:"default"},"usb"),false);
  assert.deepEqual(calls,["usb"]);
  const x={source:"lol",playing:true,match_id:"a",key:"gold",dead:false,id:8,fresh:true,speak_for:1.25};
  assert.equal(deadline(x,1000,1900),2250);
  assert.equal(deadline({...x,key:"ai"},1000,8900),9000);
  assert.equal(deadline({...x,speak_for:0},1000,1000),-Infinity);
  assert.equal(deadline({...x,speak_for:NaN},1000,1000),-Infinity);
  assert.equal(same(x,x),true);
  for (const change of [{id:9},{match_id:"b"},{match_id:""},{fresh:false},{playing:false},{dead:true},{source:"demo"},{key:"idle"}])
    assert.equal(same(x,{...x,...change}),false,JSON.stringify(change));
  const ai={...x,key:"ai",level:3,gold:940,alive:[[3,5],[3,5]],hp:28};
  assert.equal(same(ai,{...ai,key:"gold",hp:30}),true);
  for (const change of [{hp:31},{gold:100},{alive:[[3,5],[2,5]]},{level:4}])assert.equal(same(ai,{...ai,...change}),false);
  const f={source:"feed",clock:"01:59",hp:39,playing:true,combat:false};
  assert.equal(same(f,{...f,clock:"02:00"}),true);
  for(const change of [{clock:"02:07"},{clock:"01:50"},{hp:30},{combat:true}])assert.equal(same(f,{...f,...change}),false);
  for(const kind of ["pop","pip"]){
    const wav=Buffer.from(blip(kind)), samples=new Int16Array(wav.buffer,wav.byteOffset+44,(wav.length-44)/2);
    assert.equal(wav.toString("ascii",0,4),"RIFF");
    assert.equal(wav.readUInt32LE(4),wav.length-8);
    assert.equal(wav.readUInt32LE(40),wav.length-44);
    assert.equal(wav.readUInt32LE(24),24000);
    assert.equal(samples[0],0);
    assert.equal(samples.at(-1),0);
    assert.ok(samples.length<=7200);
    assert.ok(Math.max(...samples)>2000 && Math.max(...samples)<20000);
  }
  assert.notDeepEqual(blip("pip"),blip("pop"));
  console.log("Output checks passed: settings, routing, state, deadlines and two WAV alerts.");
}
check().catch(e=>{console.error(e);process.exitCode=1;});
