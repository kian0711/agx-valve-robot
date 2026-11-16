const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(process.argv[2]||require('path').resolve(__dirname,'../../agx_studio_web/static/dog_ops_ui-1.html'),'utf8');
const a=source.indexOf("$('returnArm').onclick"),b=source.indexOf("$('relocalize').onclick",a);
const els={},calls=[];
const ctx={opsReturnPending:false,opsOwnReturnActive:false,opsReturnClient:'ui',opsReturnSeq:null,opsReturnCounter:0,
 $:id=>els[id]||(els[id]={value:'10'}),run:fn=>fn(),runAction:(_key,fn)=>fn(),confirm:()=>true,message:()=>{},
 api:async(action,data)=>{calls.push({action,data});return{}},refreshRecovery:async()=>{}};
vm.createContext(ctx);vm.runInContext(source.slice(a,b),ctx);
(async()=>{
 await els.returnArm.onclick();assert.equal(calls[0].action,'recovery/return');assert.equal(calls[0].data.seq,1);
 ctx.opsOwnReturnActive=true;await els.stopRecovery.onclick();assert.equal(calls[1].data.seq,1);
 ctx.opsOwnReturnActive=false;await els.recoverArm.onclick();assert.equal(calls[2].action,'recovery/start');
 await els.stopRecovery.onclick();assert.deepEqual(calls[3].data,{});
 console.log('Dog ops: normal return, scoped cancel, explicit recovery and global stop passed.');
})().catch(e=>{console.error(e);process.exit(1)});
