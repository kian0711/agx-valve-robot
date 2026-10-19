const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=process.argv.includes('--stdin')?fs.readFileSync(0,'utf8'):fs.readFileSync(__dirname+'/arm_ui.py','utf8');
const action=source.slice(source.indexOf('async function goValveRecognitionPosition('),source.indexOf('setInterval(()=>{const pose=armData?.saved_pose'));
const render=source.slice(source.indexOf('const armPose=armData.saved_pose'),source.indexOf("if(poseActive)document.querySelectorAll"));
function setup(ready=true){
 const elements={},sent=[],recoveries=[];
 const el=id=>elements[id]??=( {disabled:false,textContent:id.endsWith('Data')?JSON.stringify({name:id}):'',value:'10',reportValidity:()=>true});
 const controls={recognition:{button:'one',status:'oneStatus',speed:'oneSpeed',record:'oneData'},handle_horizontal:{button:'two',status:'twoStatus',speed:'twoSpeed',record:'twoData'}};
 const s={savedPosePending:false,savedPoseSelected:'recognition',armPreparation:null,holding:null,sharedRecovery:{active:false,phase:'done',pose_id:'initial'},sharedRecoverySeq:null,sharedRecoveryError:null,lastPoseRoute:null,
 armData:{execution_ready:ready,telemetry:{fresh:true,busy:null,controller_active:false},saved_pose:{active:false,phase:'done'}},armStatusAt:Date.now(),armSeq:0,armClient:'test',savedPoseSequence:null,savedPoseControls:controls,savedPoseBlock:()=>'',
 document:{getElementById:el},confirm:()=>true,AbortSignal,Date,Promise,setTimeout,
 recoveryApi:async(action,data)=>{recoveries.push({action,data});return {active:true,phase:'recovering',pose_id:data.pose_id};},stopSharedRecovery:()=>{s.sharedRecoverySeq=null;},
 fetch:async(url,opt)=>{
  if(url==='/api/arm'){const d=JSON.parse(opt.body);sent.push(d);if(s.reject) return {ok:true,json:async()=>({ok:false,message:'test rejection'})};s.armData.saved_pose={active:true,phase:'planning',client:'test',seq:d.seq,pose_id:d.pose_id};return {ok:true,json:async()=>({ok:true})};}
  return {ok:true,json:async()=>s.armData};
 }};
 vm.createContext(s);vm.runInContext(action,s);
 return {s,sent,recoveries,elements,render:()=>{s.t=s.armData.telemetry;vm.runInContext('{'+render+'}',s);}};
}
(async()=>{
 const a=setup();await a.s.goValveRecognitionPosition('recognition');
 assert.equal(a.sent[0].cmd,'saved_pose_move');assert.equal(a.recoveries.length,0);
 a.render();assert(a.elements.two.disabled,'next disabled while first active');
 a.s.armData.saved_pose.active=false;a.s.armData.saved_pose.phase='done';
 a.render();assert.equal(a.elements.two.disabled,false,'next unlocked after actual completion, despite old recovery record');
 assert(a.elements.oneStatus.textContent.includes('已完成'));
 await a.s.goValveRecognitionPosition('handle_horizontal');
 assert.deepEqual(a.sent.map(x=>x.pose_id),['recognition','handle_horizontal']);assert.equal(a.recoveries.length,0);
 const before=a.sent.length;await a.s.goValveRecognitionPosition('recognition');assert.equal(a.sent.length,before,'active motion rejects another click');
 const b=setup(false);await b.s.goValveRecognitionPosition('recognition');assert.equal(b.sent.length,0);assert.equal(b.recoveries[0].action,'start');
 const c=setup();c.s.reject=true;await c.s.goValveRecognitionPosition('recognition');assert(c.sent.some(x=>x.cmd==='stop'&&x.seq===1));assert.equal(c.s.savedPosePending,false);
 const d=setup();d.s.armData.telemetry.stop_pending=true;await d.s.goValveRecognitionPosition('recognition');assert.equal(d.sent.length,0);
 console.log('PASS manual completion -> next click; busy and stop guards; direct vs recovery; submission failure cancellation');
})().catch(e=>{console.error(e);process.exitCode=1;});
