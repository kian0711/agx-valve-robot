// Unit-test the event adapter in isolation, without a browser or network.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(process.argv[2],'utf8');
const code=source.slice(source.indexOf('function sendRelease('),source.indexOf('function selectedJointStep('));
const sent=[],timers=[];
const scope={holding:null,activePress:null,armSeq:0,armClient:'unit-test',AbortController,armControlReady:false,armControlSocket:null,
 performance:{now:()=>1},fetch:(_,o)=>{sent.push(JSON.parse(o.body));return Promise.resolve({});},
 setTimeout:(f)=>timers.push(f),armPost:(d)=>sent.push(d)};
vm.createContext(scope);vm.runInContext(code,scope);
function button(){let captured=null;return {disabled:false,classList:{add(){},remove(){}},setAttribute(){},
 setPointerCapture(id){captured=id;},hasPointerCapture(id){return captured===id;},releasePointerCapture(){captured=null;},
 getBoundingClientRect:()=>({left:0,right:100,top:0,bottom:100})};}
const event=(stamp,id=1)=>({button:0,pointerId:id,timeStamp:stamp,preventDefault(){}});
const a=button(),b=button();scope.bindHoldButton(a,()=>({cmd:'joint_start'}));scope.bindHoldButton(b,()=>({cmd:'jog_start'}));
a.onpointerdown(event(1));assert.equal(sent[0].cmd,'joint_start');assert.equal(scope.holding,1);
a.onpointerup(event(2));assert.equal(scope.holding,null);assert.equal(sent[1].cmd,'jog_stop');assert.equal(sent[1].seq,1);
b.onpointerdown(event(4));assert.equal(scope.holding,2);
a.onlostpointercapture(event(3));assert.equal(scope.holding,2,'Old release cannot stop a new button');
b.onpointermove({...event(5),pointerType:'mouse',buttons:1,clientX:101,clientY:50});assert.equal(scope.holding,null,'Moving outside stops');
a.onpointerdown(event(6));a.onpointercancel(event(7));assert.equal(scope.holding,null,'Touch cancel stops');
a.onkeydown({key:'Enter',repeat:false,timeStamp:8,preventDefault(){}});assert.equal(scope.holding,4);
a.onkeyup({key:'Enter',timeStamp:9,preventDefault(){}});assert.equal(scope.holding,null,'Key release stops');
console.log('Press/release, outside, cancellation, keyboard and old-event tests PASS');
