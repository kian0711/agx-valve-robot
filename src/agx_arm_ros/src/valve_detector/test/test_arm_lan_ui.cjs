/* Run production connection/lifecycle code with an Internet-offline local AP. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../../agx_studio_web/static/arm_ui-1.html'),'utf8');
const control=source.slice(source.indexOf('let armControlSocket='),source.indexOf('function continuousSpeeds'));
const refresh=source.slice(source.indexOf('async function armRefresh()'),source.indexOf('connectArmControl();setInterval'));
const release=source.split('\n').find(s=>s.startsWith('function releaseArm()'));
const cancel=source.split('\n').find(s=>s.startsWith('function cancelArmPreparation()'));
function setup(){
 const elements=new Map(),events={},timers=new Map(),sockets=[],calls=[],stops=[],errors=[];let serial=0;
 const element=id=>{if(!elements.has(id))elements.set(id,{textContent:'',disabled:true,classList:{remove(){}},setAttribute(){},hasPointerCapture(){return false;}});return elements.get(id);};
 const jog=element('jog');
 const c={navigator:{onLine:false},URL,AbortController,AbortSignal,Date,console,
  document:{hidden:false,getElementById:element,querySelectorAll:()=>[jog],addEventListener(){}},
  window:{agxControlUrl:()=> 'ws://10.42.0.1/control',addEventListener:(n,f)=>{events[n]=f;}},
  setTimeout:(fn,delay)=>{timers.set(++serial,{fn,delay});return serial;},clearTimeout:id=>timers.delete(id),
  WebSocket:class{constructor(url){this.url=url;sockets.push(this);}close(){this.closed=true;}},
  fetch:async(url,options)=>{calls.push({url,options});return {ok:true,json:async()=>({ok:true,jog_ready:true,telemetry:{fresh:true,error:0,arm_status:0}})};},
  armPollBusy:false,armSeq:0,holding:null,activePress:null,awaitingJogStop:false,armPreparation:null,
  armData:null,armStatusAt:0,sharedRecovery:{},savedPoseControls:{},savedPosePending:false,lastPoseRoute:null,sharedRecoveryError:null,
  trace:[],lastArmEvent:0,humanizeArmReason:s=>s,drawArm(){},reportArmUiError:e=>errors.push(e),sendRelease:seq=>stops.push(seq)};
 vm.createContext(c);vm.runInContext(control+'\n'+refresh+'\n'+release+'\n'+cancel,c);
 return {c,events,timers,sockets,calls,stops,errors,jog,element,get:expression=>vm.runInContext(expression,c)};
}
const settle=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 let t=setup();t.c.connectArmControl();assert.equal(t.sockets.length,1);assert.equal(t.sockets[0].url,'ws://10.42.0.1/control');
 t.sockets[0].onmessage({data:JSON.stringify({type:'control_ready'})});await settle();
 assert.equal(t.get('armControlReady'),true);assert.equal(t.get('armControlTransport'),'ws');assert.match(t.element('armControlLink').textContent,/已连接/);
 assert.equal(t.calls[0].url,'/api/arm/status');assert.equal(t.errors.length,0);assert.equal(t.jog.disabled,false);
 // HTTP fallback also relies on a real response while navigator reports false.
 t=setup();await t.c.useArmHttpControl();await settle();assert.equal(t.get('armControlReady'),true);assert.equal(t.get('armControlTransport'),'http');
 // An actual failed local request still blocks controls and schedules recovery.
 t=setup();t.c.fetch=async()=>{throw Error('local link unavailable');};await t.c.useArmHttpControl();
 assert.equal(t.get('armControlReady'),false);assert.equal(t.jog.disabled,true);assert.ok([...t.timers.values()].some(x=>x.delay===1800));
 // An offline event releases the old press and preparation before probing LAN.
 t=setup();t.c.connectArmControl();t.c.holding=7;let aborted=false;t.c.armPreparation={abort(){aborted=true;}};
 t.events.offline();await settle();assert.equal(t.c.holding,null);assert.equal(aborted,true);assert.deepEqual(t.stops,[7]);assert.equal(t.sockets[0].closed,true);assert.equal(t.jog.disabled,true);
 const probe=[...t.timers.values()].find(x=>x.delay===0);assert.ok(probe);probe.fn();assert.equal(t.sockets.length,2);
 t.sockets[1].onmessage({data:JSON.stringify({type:'control_ready'})});await settle();
 assert.equal(t.get('armControlReady'),true);assert.equal(t.c.holding,null);assert.deepEqual(t.stops,[7]);
 assert.ok(t.calls.every(x=>x.url==='/api/arm/status'&&!x.options.method));
 // Leaving the page still closes its controls and cannot reconnect or poll.
 t=setup();t.events.pagehide();t.c.connectArmControl();await t.c.armRefresh();assert.equal(t.sockets.length,0);assert.equal(t.calls.length,0);
 // A stale/error status cannot enable jog buttons even on an established socket.
 t=setup();t.c.fetch=async()=>({ok:true,json:async()=>({jog_ready:false,telemetry:{fresh:false,error:1}})});
 t.c.connectArmControl();t.sockets[0].onmessage({data:JSON.stringify({type:'control_ready'})});await settle();assert.equal(t.jog.disabled,true);
 console.log('PASS 6 LAN/lifecycle scenarios: Internet-offline WS, HTTP fallback, real failure, stop-before-probe/no replay, page exit, stale feedback.');
})().catch(e=>{console.error(e);process.exitCode=1;});
