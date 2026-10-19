const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(__dirname+'/arm_candidate.py','utf8');
const start=source.indexOf('async function armRefresh()'),end=source.indexOf('connectArmControl();setInterval(armRefresh',start);
let stopped=0,released=0;
const buttons=Array.from({length:12},()=>({disabled:false}));const nodes=new Map();
const context={armPollBusy:false,armStatusAt:Date.now(),armData:{saved_pose:{active:true,client:'ours'}},armClient:'ours',AbortController,AbortSignal,setTimeout,clearTimeout,Date,JSON,
 document:{querySelectorAll:s=>{assert(s.includes('#goInitial'));return buttons;},getElementById:id=>{if(!nodes.has(id))nodes.set(id,{});return nodes.get(id);}},
 fetch:async(path,options)=>{if(options?.method==='POST'){assert.equal(JSON.parse(options.body).cmd,'stop');stopped++;return {};}throw Error('Failed to fetch');},
 releaseArm:()=>released++,reportArmUiError:()=>{}};
vm.createContext(context);vm.runInContext(source.slice(start,end),context);
(async()=>{await context.armRefresh();assert.equal(context.armData,null);assert.equal(context.armStatusAt,0);assert.equal(context.armPollBusy,false);assert.equal(stopped,1);assert.equal(released,1);assert(buttons.every(b=>b.disabled));console.log('PASS: failed status clears stale readiness, disables all pose/jog controls, requests stop and unlocks next poll');
const xyz=fs.readFileSync(__dirname+'/xyz_candidate.py','utf8');const script=xyz.match(/<script>([\s\S]*?)<\/script>/)[1];
const els=new Map();let polls=0;const intervals=[];
const c={document:{getElementById:id=>{if(!els.has(id))els.set(id,{});return els.get(id);}},window:{addEventListener:()=>{}},Date,Math,Number,AbortSignal,JSON,
 setInterval:f=>intervals.push(f),setTimeout:()=>{},fetch:async(path,opts)=>{polls++;assert(opts.signal);throw Error('network down');}};
vm.createContext(c);vm.runInContext(script,c);await new Promise(r=>setImmediate(r));
assert(els.get('xyzExecute').disabled);assert(els.get('xyzPreview').disabled);assert(els.get('xyzCurrent').disabled);assert.equal(polls,1);
console.log('PASS: XYZ disconnected state invalidates position and disables execution/preview/current-position actions');
})().catch(e=>{console.error(e);process.exitCode=1;});
