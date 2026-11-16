const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../../agx_chassis_bridge/static/chassis_direction-1.html'),'utf8');
const code=source.slice(source.indexOf('function sendRealtime'),source.indexOf('function press('))+'\n'+source.slice(source.indexOf('async function poll()'),source.indexOf('setInterval(poll,600)'));
function setup(){
 const events={},calls=[],sockets=[],timers=[],els={};const el=id=>els[id]??=( {textContent:'',disabled:true});
 const button={disabled:true,classList:{remove(){}}};
 const c={navigator:{onLine:false},document:{hidden:false},window:{agxControlUrl:()=> 'ws://10.42.0.1/control',addEventListener:(n,f)=>events[n]=f},
  driveSocket:null,driveReady:false,driveRetryTimer:null,networkEpoch:0,connected:false,client:'fixture',seq:0,held:null,polling:false,posturePending:false,driveActive:false,
  buttons:[button],el,connectNotice:{hidden:false},connectText:{textContent:''},postureButtons(){},startVisionCamera(){},refreshDogCamera(){},
  setTimeout:(fn,delay)=>{timers.push({fn,delay});return timers.length;},clearTimeout(){},
  api:async data=>{calls.push(data);return {ok:true,connected:true,active:false,message:'ready'};},
  WebSocket:class{static OPEN=1;static CONNECTING=0;constructor(url){this.url=url;this.readyState=0;this.bufferedAmount=0;this.sent=[];sockets.push(this);}close(){this.closed=true;this.readyState=3;}send(raw){this.sent.push(JSON.parse(raw));}}};
 vm.createContext(c);vm.runInContext(code,c);return {c,events,calls,sockets,timers,button,els};
}
const settle=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 let t=setup();t.c.connectRealtime();assert.equal(t.sockets.length,1);assert.equal(t.sockets[0].url,'ws://10.42.0.1/control');
 t.sockets[0].readyState=1;t.sockets[0].onmessage({data:'{"type":"control_ready"}'});assert.equal(t.c.driveReady,true);
 await t.c.poll();assert.equal(t.c.connected,true);assert.equal(t.button.disabled,false);assert.deepEqual(t.calls,[undefined]);
 t=setup();t.c.api=async()=>{throw Error('local endpoint unavailable');};await t.c.poll();assert.equal(t.c.connected,false);assert.equal(t.button.disabled,true);
 // A current press is stopped before the hint triggers a fresh LAN connection.
 t=setup();t.c.connectRealtime();const old=t.sockets[0];old.readyState=1;t.c.driveReady=true;t.c.connected=true;t.c.seq=8;t.c.held={seq:8};
 t.events.offline();await settle();assert.equal(t.c.held,null);assert.equal(old.closed,true);assert.equal(t.sockets.length,2);assert.equal(t.c.driveReady,false);
 assert.deepEqual(old.sent.map(x=>x.cmd),['chassis_stop']);assert.ok(t.calls.some(x=>x?.action==='stop'&&x.seq===8));
 t.sockets[1].readyState=1;t.sockets[1].onmessage({data:'{"type":"control_ready"}'});await t.c.poll();assert.equal(t.c.driveReady,true);assert.equal(t.c.held,null);
 assert.ok(t.calls.every(x=>x===undefined||x.action==='stop'));assert.equal(t.sockets[1].sent.length,0);
 console.log('PASS 3 chassis LAN scenarios: Internet-offline socket/status, actual failure, stop-before-reconnect without replay.');
})().catch(e=>{console.error(e);process.exitCode=1;});
