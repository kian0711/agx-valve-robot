const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const file=process.argv[2],source=fs.readFileSync(file,'utf8');
const start=source.indexOf('function sendRelease('),end=source.indexOf("['X','Y','Z','Rx','Ry','Rz'].forEach",start);
assert(start>=0&&end>start);
let sent=[],timers=[],interval;
const scope={holding:null,activePress:null,armSeq:0,armClient:'test-client',AbortController,performance:{now:()=>1},armControlReady:true,
 armControlSocket:{readyState:1,send:s=>sent.push({...JSON.parse(s),transport:'ws'})},
 fetch:(_,o)=>{sent.push({...JSON.parse(o.body),transport:'http'});return Promise.resolve({});},
 setTimeout:f=>{timers.push(f)},setInterval:f=>{interval=f},armPost:d=>sent.push(d)};
vm.createContext(scope);vm.runInContext(source.slice(start,end),scope);
const heartbeat=source.split('\n').find(s=>s.startsWith('setInterval(()=>{if(holding!==null)armPost({cmd:\'jog_heartbeat\''));assert(heartbeat);vm.runInContext(heartbeat,scope);
function button(){let captured=null;return {disabled:false,classList:{add(){},remove(){}},setAttribute(){},setPointerCapture:i=>captured=i,hasPointerCapture:i=>captured===i,releasePointerCapture:()=>captured=null,getBoundingClientRect:()=>({left:0,right:100,top:0,bottom:100})};}
const event=(stamp,id=1)=>({button:0,pointerId:id,timeStamp:stamp,preventDefault(){}});
for(const axis of [0,1,2]){
 const b=button();scope.bindHoldButton(b,()=>({cmd:'jog_start',axis,direction:1}));sent=[];
 b.onpointerdown(event(1));const seq=scope.holding;assert(seq!==null);
 for(let i=0;i<20;i++)interval();
 assert.equal(sent.filter(d=>d.cmd==='jog_start').length,1);
 assert.equal(sent.filter(d=>d.cmd==='jog_heartbeat').length,20);
 assert.equal(sent.filter(d=>d.cmd==='jog_stop').length,0);
 assert.equal(scope.holding,seq,'Holding must not stop after heartbeat cycles');
 b.onpointerup(event(4000));assert.equal(scope.holding,null);assert(sent.some(d=>d.cmd==='jog_stop'&&d.transport==='ws'));assert(sent.some(d=>d.cmd==='jog_stop'&&d.transport==='http'));
 const count=sent.filter(d=>d.cmd==='jog_heartbeat').length;interval();assert.equal(sent.filter(d=>d.cmd==='jog_heartbeat').length,count,'Release ends heartbeat');
}
const b=button();scope.bindHoldButton(b,()=>({cmd:'jog_start',axis:2,direction:1}));b.onpointerdown(event(5000));b.onpointercancel(event(5001));assert.equal(scope.holding,null);
b.onkeydown({key:'Enter',repeat:false,timeStamp:6000,preventDefault(){}});assert(scope.holding!==null);b.onkeyup({key:'Enter',timeStamp:6001,preventDefault(){}});assert.equal(scope.holding,null);
console.log('PASS: live XYZ event handlers hold for 20 heartbeat cycles, send no premature stop, release via WS+HTTP and end heartbeat; pointer cancellation and keyboard release stop');
