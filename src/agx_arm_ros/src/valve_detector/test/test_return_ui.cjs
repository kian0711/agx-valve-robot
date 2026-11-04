const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(process.argv[2]||require('path').resolve(__dirname,'../../agx_studio_web/static/arm_ui-1.html'),'utf8');
const block=source.slice(source.indexOf('function returnBlockReason'),source.indexOf("window.addEventListener('keydown',e=>{if(e.key==='Escape'&&armData"));
const elements={status:{textContent:''},speed:{value:'10',reportValidity:()=>true},record:{textContent:'{"name":"初始位置"}'},button:{disabled:false}};
const ctx={savedPosePending:false,sharedRecovery:{active:false},armPreparation:null,holding:null,
 armData:{telemetry:{fresh:true,stop_pending:true,controller_active:true},execution_ready:false},armStatusAt:Date.now(),
 savedPoseControls:{initial:{status:'status',speed:'speed',record:'record',button:'button'}},savedPoseBlock:()=>'',
 document:{getElementById:id=>elements[id]},confirm:()=>true,armSeq:5,armClient:'ui',calls:[],
 recoveryApi:async function(action,data){ctx.calls.push({action,data});return {active:true,phase:'waiting_stop'};}};
vm.createContext(ctx);vm.runInContext(block,ctx);
(async()=>{
 assert.equal(ctx.returnBlockReason(),'');
 await ctx.goValveRecognitionPosition('initial');
 assert.equal(ctx.calls.length,1);assert.equal(ctx.calls[0].action,'return');assert.equal(ctx.calls[0].data.seq,6);
 assert.equal(ctx.sharedRecoverySeq,6);assert.equal(ctx.savedPosePending,false);
 await ctx.goValveRecognitionPosition('initial');assert.equal(ctx.calls.length,1);assert.match(elements.status.textContent,/已有位置请求/);
 ctx.sharedRecovery={};ctx.armData.telemetry={fresh:true,busy:'executing'};
 await ctx.goValveRecognitionPosition('initial');assert.equal(ctx.calls.length,1);assert.match(elements.status.textContent,/当前动作尚未结束/);
 ctx.armData.telemetry={fresh:false};await ctx.goValveRecognitionPosition('initial');assert.match(elements.status.textContent,/状态未更新/);
 console.log('Frontend: pending-stop accepted; single backend route; duplicate, busy, stale requests explained.');
})().catch(e=>{console.error(e);process.exit(1)});

(async()=>{
 const poll=source.slice(source.indexOf('async function refreshSharedRecovery'),source.indexOf('setInterval(refreshSharedRecovery'));
 const state={sharedRecoveryPollBusy:false,sharedRecovery:{active:false},armClient:'ui',sharedRecoverySeq:null,recoveryApi:async()=>{throw Error('temporary failure')}};
 vm.createContext(state);vm.runInContext(poll,state);
 await state.refreshSharedRecovery();assert.equal(state.sharedRecovery.unavailable,true);
 state.recoveryApi=async()=>({active:false});await state.refreshSharedRecovery();
 assert.ok(!state.sharedRecovery.unavailable);assert.equal(state.sharedRecoveryPollBusy,false);
 console.log('Frontend: recovery polling error clears automatically after successful retry.');
})().catch(e=>{console.error(e);process.exitCode=1});
