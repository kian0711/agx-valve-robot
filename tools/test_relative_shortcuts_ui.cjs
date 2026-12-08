// Offline DOM/command checks; this process never connects to a robot.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..');
const html=fs.readFileSync(path.join(root,'src/agx_arm_ros/src/agx_studio_web/static/arm_ui-1.html'),'utf8');
for(const match of html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g))new vm.Script(match[1]);
const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);assert.equal(new Set(ids).size,ids.length);
const start=html.indexOf('const relativeNames='),end=html.indexOf("window.addEventListener('keydown'",start);
assert(start>=0&&end>start);
const nodes=Object.fromEntries(['relativeZ90','relativeX15','relativeStatus'].map(id=>[id,{disabled:false,textContent:''}]));
const calls=[],intervals=[],events={};let confirms=true,blocked='';
const context={document:{hidden:false,getElementById:id=>nodes[id],addEventListener:(type,fn)=>events[type]=fn},
 window:{addEventListener:(type,fn)=>events[type]=fn},setInterval:fn=>intervals.push(fn),
 armData:{boot_home:{ready:true}},armSeq:0,savedPosePending:false,lastPoseRoute:null,sharedRecovery:{},sharedRecoveryError:null,sharedRecoverySeq:null,
 returnBlockReason:()=>blocked,confirm:()=>confirms,humanizeArmReason:s=>s,
 recoveryApi:async(action,data)=>{if(action==='return'){calls.push(['start',data.pose_id,data.speed_deg_s]);return {pose_id:data.pose_id,active:true};}calls.push([action,data.seq]);return {}},
 stopSharedRecovery:()=>{calls.push(['stop']);context.sharedRecoverySeq=null}};
vm.createContext(context);vm.runInContext(html.slice(start,end),context);
(async()=>{
 confirms=false;await context.armRelative('relative_base_x15');assert.equal(calls.length,0);
 confirms=true;blocked='busy';await context.armRelative('relative_base_z90');assert.equal(calls.length,0);
 blocked='';context.armData.boot_home.ready=false;await context.armRelative('relative_base_x15');assert.equal(calls.length,0);
 context.armData.boot_home.ready=true;await context.armRelative('relative_base_x15');assert.deepEqual(calls[0],['start','relative_base_x15',10]);
 await context.armRelative('relative_base_z90');assert.equal(calls.length,1);
 await intervals[0]();assert(nodes.relativeZ90.disabled&&nodes.relativeX15.disabled);
 assert.deepEqual(calls[1],['heartbeat',1]);
 context.document.hidden=true;events.visibilitychange();assert.deepEqual(calls[2],['stop']);
 context.document.hidden=false;await context.armRelative('relative_base_z90');assert.equal(calls[3][1],'relative_base_z90');
 events.pagehide();assert.deepEqual(calls[4],['stop']);
 console.log('Web syntax, IDs, fixed actions, duplicate/boot/confirmation gates, heartbeat and leave-stop passed');
})().catch(e=>{console.error(e);process.exitCode=1});
