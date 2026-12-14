// Run with Node; all transports and robot actions are mocked.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const arm=fs.readFileSync(path.join(__dirname,'../static/arm_ui-1.html'),'utf8');
const drive=fs.readFileSync(path.join(__dirname,'../../agx_chassis_bridge/static/chassis_direction-1.html'),'utf8');
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject};};
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function armHarness(fetch){
 const sockets=[],timers=new Map(),events={},elements={};let serial=0;
 const c={navigator:{onLine:true},holding:null,releases:0,refreshes:0,AbortSignal,fetch,
  document:{hidden:false,getElementById:id=>elements[id]||(elements[id]={textContent:''}),querySelectorAll:()=>[],addEventListener:()=>{}},
  window:{agxControlUrl:()=> 'ws://robot/control',addEventListener:(k,v)=>events[k]=v},
  setTimeout:(fn,ms)=>{const id=++serial;timers.set(id,{fn,ms});return id;},clearTimeout:id=>timers.delete(id),
  releaseArm:()=>{if(c.holding!==null)c.releases++;c.holding=null;},cancelArmPreparation:()=>{},armRefresh:()=>c.refreshes++,
  WebSocket:class{constructor(){sockets.push(this);}close(){this.onclose?.({code:1006});}send(){throw Error('unexpected movement command');}}};
 const sessionCheck=arm.indexOf('function checkArmSession(');
 const start=sessionCheck<0?arm.indexOf('let armControlSocket=null,'):sessionCheck;
 assert.ok(start>=0,'missing arm control script');
 vm.createContext(c);vm.runInContext(arm.slice(start,arm.indexOf('function continuousSpeeds()')),c);
 return {c,sockets,timers,events,run:s=>vm.runInContext(s,c),ready:s=>s.onmessage({data:JSON.stringify({type:'control_ready'})})};
}
function driveHarness(api){
 const events={},elements={},intervals=[];
 const c={api,driveReady:false,driveSocket:null,driveRetryTimer:null,clearTimeout:()=>{},connectRealtime:()=>{},navigator:{onLine:true},held:null,seq:0,networkEpoch:0,connected:false,polling:false,driveActive:false,posturePending:false,client:'test',buttons:[],releases:0,
  el:id=>elements[id]||(elements[id]={}),connectNotice:{},connectText:{},postureButtons:()=>{},
  release:()=>{c.releases++;c.held=null;},window:{addEventListener:(k,v)=>events[k]=v},setInterval:fn=>intervals.push(fn),
  startVisionCamera:()=>{},refreshDogCamera:()=>{}};
 vm.createContext(c);vm.runInContext(drive.slice(drive.indexOf('let pulsing=false;'),drive.indexOf('setInterval(poll,600);')),c);
 return {c,events,intervals,run:s=>vm.runInContext(s,c)};
}
(async()=>{
 let p=deferred(),h=armHarness(()=>p.promise);h.run('connectArmControl()');h.ready(h.sockets[0]);assert.equal(h.run('armControlReady'),true);
 h.c.holding=1;h.sockets[0].onclose({code:1006});assert.equal(h.c.releases,1);assert.equal(h.run('armControlReady'),false);
 p.reject(Error('offline'));await tick();assert.equal(h.run('armControlReady'),false,'failed fallback cannot claim connected');
 h.run('connectArmControl()');h.ready(h.sockets[1]);h.sockets[0].onclose({code:1006});assert.equal(h.run('armControlReady'),true,'stale socket callback ignored');
 h.c.holding=2;h.events.offline();assert.equal(h.c.holding,null);assert.equal(h.run('armControlReady'),false);
 h.events.online();h.ready(h.sockets[2]);assert.equal(h.c.holding,null,'reconnect must not resume old hold');
 p=deferred();h=armHarness(()=>p.promise);h.run('useArmHttpControl()');h.events.offline();p.resolve({ok:true,json:async()=>({})});await tick();assert.equal(h.run('armControlReady'),false,'stale probe cannot restore readiness');
 h=armHarness(async()=>({ok:true,json:async()=>({})}));await h.run('useArmHttpControl()');h.run('connectArmControl()');h.c.holding=3;h.ready(h.sockets[0]);assert.equal(h.c.holding,3,'do not switch transport during an active HTTP hold');assert.equal(h.run('armControlTransport'),'http');
 h.c.holding=4;h.events.online();assert.equal(h.c.holding,null,'new network reconnect clears hold');
 p=deferred();let d=driveHarness(()=>p.promise);d.c.held={seq:1};const pendingPulse=d.intervals[0]();d.c.held={seq:2};p.reject(Error('old heartbeat failed'));await pendingPulse;assert.equal(d.c.held.seq,2);assert.equal(d.c.releases,0);
 p=deferred();d=driveHarness(()=>p.promise);d.c.held={seq:1};const activePulse=d.intervals[0]();p.reject(Error('current heartbeat failed'));await activePulse;assert.equal(d.c.held,null);
 p=deferred();d=driveHarness(()=>p.promise);const pendingPoll=d.run('poll()');d.events.offline();p.resolve({connected:true,active:false,message:'old status'});await pendingPoll;assert.equal(d.c.connected,false,'pre-disconnect status must not enable buttons');
 p=deferred();d=driveHarness(()=>p.promise);const oldPoll=d.run('poll()');d.c.seq=2;d.c.held={seq:2};p.reject(Error('old poll failed'));await oldPoll;assert.equal(d.c.held.seq,2,'old poll error must not cancel new hold');
 let probes=0;h=armHarness(async()=>{probes++;return {ok:true,json:async()=>({})}});await h.run('useArmHttpControl()');h.c.holding=5;await h.run('useArmHttpControl()');assert.equal(probes,1,'background probing must not interfere with active HTTP control');
 p=deferred();h=armHarness(()=>p.promise);Object.assign(h.c,{armSeq:1,armPollBusy:false,armData:{marker:'current'},AbortController});
 vm.runInContext(arm.slice(arm.indexOf('async function armRefresh()'),arm.indexOf('connectArmControl();setInterval(armRefresh')),h.c);
 const staleArmPoll=h.run('armRefresh()');h.run('++armControlEpoch');p.resolve({ok:true,json:async()=>({marker:'stale'})});await staleArmPoll;assert.equal(h.c.armData.marker,'current');assert.equal(h.c.armPollBusy,false);
 p=deferred();h.c.fetch=()=>p.promise;const oldArmError=h.run('armRefresh()');h.c.armSeq=2;h.c.holding=2;p.reject(Error('old network'));await oldArmError;assert.equal(h.c.holding,2,'stale arm status error cannot stop new command');
 console.log('PASS: reconnect, fallback, stale responses, offline release, no movement replay');
})().catch(e=>{console.error(e);process.exitCode=1});
