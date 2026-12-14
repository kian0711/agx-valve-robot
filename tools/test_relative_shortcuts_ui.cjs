// Offline DOM/command checks; this process never connects to a robot.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..');
const html=fs.readFileSync(path.join(root,'src/agx_arm_ros/src/agx_studio_web/static/arm_ui-1.html'),'utf8');
for(const match of html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g))new vm.Script(match[1]);
const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);assert.equal(new Set(ids).size,ids.length);
assert(!html.includes('relative_base_z90')&&!html.includes('relative_base_x15'));
const start=html.indexOf('const relativeNames='),end=html.indexOf("window.addEventListener('keydown'",start);
assert(start>=0&&end>start);
function fixture(saved='37.5'){
 const nodes=Object.fromEntries(['relativeX90','relativeXMinus90','relativeXAdvance','relativeXBack','relativeStatus','relativeDistance','relativeBackDistance'].map(id=>[id,{disabled:false,textContent:'',value:'15',
  checkValidity(){const n=Number(this.value);return this.value!==''&&Number.isFinite(n)&&n>=.1&&n<=100},
  reportValidity(){return this.checkValidity()},addEventListener(type,fn){this[type]=fn}}]));
 const calls=[],intervals=[],events={},storage={'arm.relativeDistanceMm':saved,'arm.relativeBackDistanceMm':'8.25'};
 let confirms=true,blocked='';
 const context={document:{hidden:false,getElementById:id=>nodes[id],addEventListener:(type,fn)=>events[type]=fn},
  window:{addEventListener:(type,fn)=>events[type]=fn},setInterval:fn=>intervals.push(fn),
  localStorage:{getItem:k=>storage[k]??null,setItem:(k,v)=>storage[k]=v},
  armData:{boot_home:{ready:true}},armSeq:0,savedPosePending:false,lastPoseRoute:null,sharedRecovery:{},sharedRecoveryError:null,sharedRecoverySeq:null,
  returnBlockReason:()=>blocked,confirm:()=>confirms,humanizeArmReason:s=>s,
  recoveryApi:async(action,data)=>{if(action==='return'){calls.push(['start',data.pose_id,data.distance_mm]);return {pose_id:data.pose_id,active:true};}calls.push([action,data.seq]);return {}},
  stopSharedRecovery:()=>{calls.push(['stop']);context.sharedRecoverySeq=null}};
 vm.createContext(context);vm.runInContext(html.slice(start,end),context);
 return {nodes,calls,intervals,events,storage,context,setConfirm:v=>confirms=v,setBlock:v=>blocked=v};
}
(async()=>{
 const f=fixture();const {nodes,calls,intervals,events,storage,context}=f;
 assert.equal(nodes.relativeDistance.value,'37.5');
 for(const value of ['', '0','-1','NaN','100.001']){
  nodes.relativeDistance.value=value;await context.armRelative('relative_base_x');assert.equal(calls.length,0);
 }
 nodes.relativeDistance.value='42.5';nodes.relativeDistance.change();assert.equal(storage['arm.relativeDistanceMm'],'42.5');
 f.setConfirm(false);await context.armRelative('relative_base_x');assert.equal(calls.length,0);
 f.setConfirm(true);f.setBlock('busy');await context.armRelative('gripper_wrist_plus90');assert.equal(calls.length,0);
 f.setBlock('');context.armData.boot_home.ready=false;await context.armRelative('relative_base_x');assert.equal(calls.length,0);
 context.armData.boot_home.ready=true;await context.armRelative('relative_base_x');assert.deepEqual(calls[0],['start','relative_base_x',42.5]);
 await context.armRelative('gripper_wrist_plus90');assert.equal(calls.length,1);
 await intervals[0]();assert(nodes.relativeX90.disabled&&nodes.relativeXAdvance.disabled&&nodes.relativeDistance.disabled);
 assert.deepEqual(calls[1],['heartbeat',1]);
 context.document.hidden=true;events.visibilitychange();assert.deepEqual(calls[2],['stop']);
 context.document.hidden=false;await context.armRelative('gripper_wrist_plus90');assert.deepEqual(calls[3],['start','gripper_wrist_plus90',undefined]);
 events.pagehide();assert.deepEqual(calls[4],['stop']);
 assert.equal(fixture('1000').nodes.relativeDistance.value,'15');
 assert.equal(fixture(storage['arm.relativeDistanceMm']).nodes.relativeDistance.value,'42.5');
 const back=fixture();
 assert.equal(back.nodes.relativeBackDistance.value,'8.25');
 for(const value of ['', '0','-1','NaN','100.001']){
  back.nodes.relativeBackDistance.value=value;await back.context.armRelative('relative_base_x_back');assert.equal(back.calls.length,0);
 }
 back.nodes.relativeBackDistance.value='12.5';back.nodes.relativeBackDistance.change();
 assert.equal(back.storage['arm.relativeBackDistanceMm'],'12.5');
 assert.equal(back.storage['arm.relativeDistanceMm'],'37.5');
 await back.context.armRelative('relative_base_x_back');assert.deepEqual(back.calls[0],['start','relative_base_x_back',12.5]);
 await back.intervals[0]();assert(back.nodes.relativeXBack.disabled&&back.nodes.relativeXMinus90.disabled&&back.nodes.relativeBackDistance.disabled);
 back.events.pagehide();await back.context.armRelative('gripper_wrist_minus90');
 assert.deepEqual(back.calls.at(-1),['start','gripper_wrist_minus90',undefined]);back.events.pagehide();
 for(const action of ['relative_base_x90','relative_base_x_minus90','prepare_base_x90','prepare_base_x_minus90']){
  const retired=fixture();await retired.context.armRelative(action);assert.equal(retired.calls.length,0);
 }
 const wrist=fixture();let warning='';wrist.context.confirm=text=>{warning=text;return false};
 await wrist.context.armRelative('gripper_wrist_minus90');assert(warning.includes('仅第 7 关节')&&warning.includes('其他六关节保持不动'));
 assert(!html.includes('preparedX90')&&!html.includes('调整姿态后'));
 console.log('Web syntax, X90, custom/persistent distance, validation, duplicate/boot gates, heartbeat and leave-stop passed');
})().catch(e=>{console.error(e);process.exitCode=1});
