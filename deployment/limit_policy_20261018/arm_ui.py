"""Markup and canvas viewer for Nero feedback and supervised jogging."""
from .speed_settings_ui import SPEED_SETTINGS_HTML
ARM_HTML = r'''
<style>.step-settings{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:18px}.step-settings label{font-size:12px;font-weight:600;color:#424245}.step-settings span{color:#86868b;font-weight:400}.step-settings input{display:block;width:100%;margin-top:8px;padding:12px 14px;border:1px solid #d2d2d7;border-radius:12px;background:white;font:inherit;font-size:16px;color:#1d1d1f}.step-settings input:focus{outline:3px solid #80bdff;outline-offset:1px}.step-settings input:disabled{background:#f1f1f4;color:#a0a0a8}</style>
<style>#arm .arm-layout{align-items:start;gap:16px}.studio-page #arm .arm-controls,#arm .arm-controls{display:block!important;min-width:0;padding:16px}.studio-page #arm .arm-layout{grid-template-columns:minmax(0,1fr) minmax(360px,1fr)}#arm .step-settings{gap:12px;margin-top:12px}#arm #jointReadout:empty{display:none}@media(max-width:800px){.studio-page #arm .arm-layout{grid-template-columns:1fr}}</style>
<section class="card arm-panel" id="arm"><div class="arm-header"><h2>机械臂工作台</h2><span>Nero · 实时 URDF 模型</span></div>
<div class="toolbar">
<button class="secondary" onclick="armAction('driver')">启动驱动</button>
<button onclick="armAction('enable')">使能</button><button class="stop" onclick="armAction('disable')">失能</button>
<button class="secondary" onclick="armAction('moveit')">启动规划服务</button>
<button class="emergency" onclick="armAction('stop')">停止运动</button>
<button class="secondary" id="teachOn" onclick="armAction('teach_on')">进入拖动示教</button>
<button class="secondary" id="teachOff" onclick="armAction('teach_off')">退出示教 · 恢复微调</button>
<button class="secondary" id="restoreMode" onclick="armAction('teach_off')">一键切回模式 1</button>
<button id="prepareArm" onclick="prepareArmExecution()">一键启动 · 准备执行</button>
</div><p id="armState">等待机械臂反馈</p><p id="armBlock"></p><p id="armEvent">连续点动：按住持续移动，松开停止。</p>
<p id="prepareArmStatus" class="hint" role="status">一键完成驱动、退出示教、使能和规划对齐；准备过程不移动到目标位置。</p>
<p class="hint">进入拖动示教前请托住机械臂。示教期间暂停页面微调，退出后按当前位置重新对齐规划。</p>
<!-- CHASSIS_DIRECTION -->
<p class="hint" id="limitRecoveryPolicy">控制前提：触及关节限位时，先低速恢复到边界内最近的安全角度（内侧 0.25°），只调整相关关节；真实反馈确认后再允许新的运动。停止始终有效。</p>
<details id="valveRecognitionPosition" open style="margin:18px 0;padding:16px;border:1px solid #e8e8ed;border-radius:14px;background:#fafafa">
<summary style="cursor:pointer;font-weight:600">阀门识别位置</summary>
<div class="toolbar" style="margin-top:12px"><label>识别位关节速度（°/s） <input id="recognitionSpeedDeg" type="number" min="0" step="any" value="30" required style="width:110px"></label><button id="goValveRecognition" onclick="goValveRecognitionPosition()" disabled>一键到阀门识别位置</button></div>
<p id="valveRecognitionStatus" class="hint" role="status">等待控制状态；点击后先规划，再按识别位速度返回。</p>
<p class="hint">已更新识别位置 · 2026-10-18 15:23:05 · 以下为记录的七关节角度。</p>
<dl style="display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));gap:12px;margin:12px 0;font-size:13px">
<div><dt>J1</dt><dd style="margin:0">−73.932°</dd></div><div><dt>J2</dt><dd style="margin:0">−96.051°</dd></div><div><dt>J3</dt><dd style="margin:0">6.785°</dd></div><div><dt>J4</dt><dd style="margin:0">69.631°</dd></div><div><dt>J5</dt><dd style="margin:0">72.940°</dd></div><div><dt>J6</dt><dd style="margin:0">30.094°</dd></div><div><dt>J7</dt><dd style="margin:0">87.938°</dd></div>
</dl>
<details><summary class="hint">查看完整关节数据（弧度）</summary><pre id="valveRecognitionJointData" style="white-space:pre-wrap;overflow-wrap:anywhere">{"name":"阀门识别位置","record":"当前关节位置_20261018_152305","joint_names":["joint1","joint2","joint3","joint4","joint5","joint6","joint7"],"joint_rad":[-1.2903568225844477,-1.6764061998330735,0.11842058974781526,1.2152902114561717,1.273043156404664,0.5252393850951735,1.5348076376187736]}</pre></details>
</details>
<details id="valveRotationPosition" open style="margin:18px 0;padding:16px;border:1px solid #e8e8ed;border-radius:14px;background:#fafafa">
<summary style="cursor:pointer;font-weight:600">旋转阀门的位置</summary>
<div class="toolbar" style="margin-top:12px"><label>旋转位关节速度（°/s） <input id="rotationSpeedDeg" type="number" min="0" step="any" value="30" required style="width:110px"></label><button id="goValveRotation" onclick="goValveRecognitionPosition('rotation')" disabled>一键到旋转阀门的位置</button></div>
<p id="valveRotationStatus" class="hint" role="status">等待控制状态与记录位置检查…</p>
<p class="hint">已更新 · 来源：2026-10-18 15:23:05 示教记录 · 以下为记录的七关节角度。</p>
<dl style="display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));gap:12px;margin:12px 0;font-size:13px">
<div><dt>J1</dt><dd style="margin:0">−73.932°</dd></div><div><dt>J2</dt><dd style="margin:0">−96.051°</dd></div><div><dt>J3</dt><dd style="margin:0">6.785°</dd></div><div><dt>J4</dt><dd style="margin:0">69.631°</dd></div><div><dt>J5</dt><dd style="margin:0">72.940°</dd></div><div><dt>J6</dt><dd style="margin:0">30.094°</dd></div><div><dt>J7</dt><dd style="margin:0">87.938°</dd></div>
</dl>
<details><summary class="hint">查看完整关节数据（弧度）</summary><pre id="valveRotationJointData" style="white-space:pre-wrap;overflow-wrap:anywhere">{"name":"旋转阀门的位置","record":"当前关节位置_20261018_152305","joint_names":["joint1","joint2","joint3","joint4","joint5","joint6","joint7"],"joint_rad":[-1.2903568225844477,-1.6764061998330735,0.11842058974781526,1.2152902114561717,1.273043156404664,0.5252393850951735,1.5348076376187736]}</pre></details>
</details>
<div class="grid arm-layout"><div class="arm-controls"><div class="subheading">末端直接控制 · 按住移动</div><div id="jogButtons" class="toolbar"></div>
<div class="step-settings"><label for="speedMm">平移速度 <span>mm/s</span><input id="speedMm" type="number" value="5" min="0" step="any" required></label>
<label for="speedDeg">旋转／关节速度 <span>°/s</span><input id="speedDeg" type="number" value="3" min="0" step="any" required></label></div>
<details><summary class="hint">规划预览步长</summary><div class="step-settings"><label for="stepMm">平移预览 <span>mm</span><input id="stepMm" type="number" value="2" min="0.5" max="5" step="0.5"></label>
<label for="stepDeg">旋转预览 <span>°</span><input id="stepDeg" type="number" value="0.5" min="0.2" max="2" step="0.1"></label></div></details>
<p class="hint">按住发送 Servo 短周期指令：X／Y／Z 沿 base_link，Rx／Ry／Rz 调整末端姿态。松开立即停止发送并关闭驱动入口，等待真实关节反馈确认停稳；确认前禁止新运动。若松开后仍移动，请使用实体急停。</p>
<button class="secondary" id="previewButton" onclick="armPreview()">按所选步长预览 X+</button><pre id="tcpReadout">TCP：--</pre>
<div id="jointReadout"></div>
</div>
<div class="arm-viewer"><div class="viewer-stage" style="position:relative;aspect-ratio:600/380;background:#f5f5f7">
<canvas id="armMeshCanvas" width="600" height="380" style="width:100%;height:100%;position:absolute;inset:0"></canvas>
<canvas id="armCanvas" width="600" height="380" style="width:100%;height:100%;position:absolute;inset:0;touch-action:none"></canvas></div>
<p class="hint">拖动旋转 · 滚轮缩放 · 橙色线条为末端轨迹</p><p id="armModelStatus" class="hint">加载 agx_arm_ws URDF 模型...</p></div></div></section>
<script>
let lastArmUiError='';
function reportArmUiError(error){let message=String(error&&error.message||error);let box=document.getElementById('armBlock');if(box)box.textContent='页面状态更新失败：'+message;if(message===lastArmUiError)return;lastArmUiError=message;fetch('/api/ui-error',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message})}).catch(()=>{});}
window.addEventListener('error',e=>reportArmUiError(e.error||e.message));
window.addEventListener('unhandledrejection',e=>reportArmUiError(e.reason));
const armClient=crypto.randomUUID?crypto.randomUUID():String(Date.now())+Math.random();
let armSeq=0,holding=null,activePress=null,armData=null,lastArmEvent=0,yaw=.7,pitch=.4,zoom=1,drag=null,trace=[];
let armPollBusy=false,armStatusAt=0;
let savedPosePending=false,savedPoseSequence=null,lastPoseRoute=null;
let sharedRecovery={unavailable:true},sharedRecoverySeq=null,sharedRecoveryPollBusy=false,sharedRecoveryError=null;
async function recoveryApi(action,data){
 const r=await fetch('/api/dog-ops/recovery'+(action?'/'+action:''),data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,client:armClient}),signal:AbortSignal.timeout(12000)}:{cache:'no-store',signal:AbortSignal.timeout(3000)});
 const d=await r.json();if(!r.ok||!d.ok)throw Error(d.message||d.error||'恢复接口不可用');return d.data;
}
function stopSharedRecovery(){if(sharedRecoverySeq===null)return;fetch('/api/dog-ops/recovery/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({client:armClient,seq:sharedRecoverySeq}),keepalive:true}).catch(()=>{});sharedRecoverySeq=null;}
async function refreshSharedRecovery(){if(sharedRecoveryPollBusy)return;sharedRecoveryPollBusy=true;try{sharedRecovery=await recoveryApi('');if(sharedRecovery.client===armClient&&sharedRecovery.seq===sharedRecoverySeq&&!sharedRecovery.active)sharedRecoverySeq=null;}catch(e){sharedRecovery={unavailable:true};if(sharedRecoverySeq!==null)stopSharedRecovery();}finally{sharedRecoveryPollBusy=false;}}
setInterval(()=>{if(sharedRecoverySeq!==null&&!document.hidden&&Date.now()-armStatusAt<=1200)recoveryApi('heartbeat',{seq:sharedRecoverySeq}).catch(()=>stopSharedRecovery());},300);
setInterval(refreshSharedRecovery,600);refreshSharedRecovery();
window.addEventListener('pagehide',stopSharedRecovery);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopSharedRecovery();});
window.addEventListener('keydown',e=>{if(e.key==='Escape')stopSharedRecovery();});
const savedPoseControls={
 recognition:{button:'goValveRecognition',status:'valveRecognitionStatus',speed:'recognitionSpeedDeg',record:'valveRecognitionJointData'},
 rotation:{button:'goValveRotation',status:'valveRotationStatus',speed:'rotationSpeedDeg',record:'valveRotationJointData'},
 handle_horizontal:{button:'goHandleHorizontal',status:'handleHorizontalStatus',speed:'handleHorizontalSpeed',record:'handleHorizontalData'},
 handle_vertical:{button:'goHandleVertical',status:'handleVerticalStatus',speed:'handleVerticalSpeed',record:'handleVerticalData'},
 initial:{button:'goInitial',status:'initialStatus',speed:'initialSpeed',record:'initialJointData'}
};
function savedPoseBlock(poseId,data){
 const record=JSON.parse(document.getElementById(savedPoseControls[poseId].record).textContent);
 if(!Array.isArray(record.joint_names)||record.joint_names.length!==7||!Array.isArray(record.joint_rad)||record.joint_rad.length!==7||record.joint_rad.some(v=>!Number.isFinite(v)))return '记录位置的七关节数据无效，暂不可执行。';
 for(let i=0;i<record.joint_names.length;i++){const limit=data?.joint_limits_deg?.[record.joint_names[i]],q=record.joint_rad[i]*180/Math.PI;
  if(!limit)return '等待模型关节限位';
  if(q<limit[0]||q>limit[1])return `记录的 J${i+1} 为 ${q.toFixed(3)}°，超出模型范围 ${limit[0].toFixed(3)}°～${limit[1].toFixed(3)}°，暂不可执行。`;
 }
 return '';
}
async function goValveRecognitionPosition(poseId='recognition'){
 if(savedPosePending||armPreparation||holding!==null||sharedRecovery.active||sharedRecovery.unavailable||armData?.saved_pose?.active||armData?.telemetry?.busy||armData?.telemetry?.controller_active||armData?.telemetry?.stop_pending||!armData?.telemetry?.fresh||Date.now()-armStatusAt>1200)return;
 const controls=savedPoseControls[poseId];if(!controls)return;
 const statusId=controls.status,block=savedPoseBlock(poseId,armData);
 if(block){document.getElementById(statusId).textContent=block;return;}
 const input=document.getElementById(controls.speed),speed=Number(input.value);
 if(!input.reportValidity()||!Number.isFinite(speed)||speed<=0){document.getElementById(statusId).textContent='关节速度必须大于零';return;}
 const name=JSON.parse(document.getElementById(controls.record).textContent).name;
 if(!confirm('将按需恢复机械臂控制并规划回到“'+name+'”。请确认底盘已停止、运动空间空旷、急停可用。'))return;
 savedPosePending=true;savedPoseSequence=++armSeq;
 sharedRecoveryError=null;
 const direct=armData.execution_ready===true;
 lastPoseRoute=direct?'direct':'recovery';
 if(!direct)sharedRecoverySeq=savedPoseSequence;
 Object.values(savedPoseControls).forEach(c=>document.getElementById(c.button).disabled=true);
 document.getElementById(statusId).textContent=direct?'正在从当前位置规划到目标…':'正在检查并恢复控制…';
 try{
  if(direct){
   const r=await fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'saved_pose_move',client:armClient,pose_id:poseId,seq:savedPoseSequence,speed_deg_s:speed}),signal:AbortSignal.timeout(5000)});
   const d=await r.json();if(!r.ok||!d.ok)throw Error(d.message||'位置动作提交失败');
   const deadline=Date.now()+4000;let acknowledged=false;
   while(Date.now()<deadline){
    const r=await fetch('/api/arm/status',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(!r.ok)throw Error('动作状态读取失败');
    const s=await r.json(),p=s.saved_pose||{};
    if(s.event?.seq===savedPoseSequence&&s.event?.type==='error')throw Error(s.event.message||'动作被拒绝');
    if(p.client===armClient&&p.seq===savedPoseSequence){
     if(['failed','stopped'].includes(p.phase))throw Error(p.message||'动作未启动');
     armData=s;armStatusAt=Date.now();acknowledged=true;break;
    }
    await new Promise(resolve=>setTimeout(resolve,60));
   }
   if(!acknowledged)throw Error('未收到动作启动确认，请检查状态后重试');
  }else sharedRecovery=await recoveryApi('start',{pose_id:poseId,seq:sharedRecoverySeq,speed_deg_s:speed,site_safe:true});
 }
 catch(e){if(direct)fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'stop',client:armClient,seq:savedPoseSequence}),keepalive:true}).catch(()=>{});else stopSharedRecovery();sharedRecoveryError={pose_id:poseId,message:String(e.message||e)};document.getElementById(statusId).textContent=sharedRecoveryError.message;}
 finally{savedPosePending=false;}
}
setInterval(()=>{const pose=armData?.saved_pose;if(savedPoseSequence!==null&&pose?.active&&pose.client===armClient&&pose.seq===savedPoseSequence){if(document.hidden||Date.now()-armStatusAt>1200)return;fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'saved_pose_heartbeat',client:armClient,seq:savedPoseSequence})}).catch(()=>{});}},300);
window.addEventListener('pagehide',()=>{if(armData?.saved_pose?.active&&armData.saved_pose.client===armClient)fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'stop',client:armClient}),keepalive:true}).catch(()=>{});});
window.addEventListener('keydown',e=>{if(e.key==='Escape'&&armData?.saved_pose?.active&&armData.saved_pose.client===armClient)armPost({cmd:'stop'});});
let armControlSocket=null,armControlReady=false;
function connectArmControl(){armControlReady=false;armControlSocket=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.hostname+':8083/control');armControlSocket.onmessage=e=>{let d;try{d=JSON.parse(e.data);}catch(err){return;}if(d.type==='control_ready'){armControlReady=true;armRefresh();}if(d.ok===false){document.getElementById('armEvent').textContent=d.message||'实时控制被拒绝';releaseArm();}};armControlSocket.onclose=()=>{armControlReady=false;releaseArm();setTimeout(connectArmControl,1000);};armControlSocket.onerror=()=>{armControlReady=false;releaseArm();};}
function continuousSpeeds(){let a=document.getElementById('speedMm'),b=document.getElementById('speedDeg');if(!a.reportValidity()||!b.reportValidity())return null;if(![Number(a.value),Number(b.value)].every(v=>Number.isFinite(v)&&v>0)){document.getElementById('armEvent').textContent='速度必须是大于零的有限数值';return null;}return {speed_mm_s:Number(a.value),speed_deg_s:Number(b.value)};}
function jogSteps(){let mm=document.getElementById('stepMm'),deg=document.getElementById('stepDeg');if(!mm.reportValidity()||!deg.reportValidity())return null;return {step_mm:Number(mm.value),step_deg:Number(deg.value)};}
async function armPost(data,options={}){data.client=armClient;if(['preview','joint_preview'].includes(data.cmd)){let speeds=continuousSpeeds();if(!speeds)return;Object.assign(data,speeds);}if(['jog_start','joint_start','jog_heartbeat'].includes(data.cmd)){if(!armControlReady||!armControlSocket||armControlSocket.readyState!==1){document.getElementById('armEvent').textContent='实时控制连接未就绪';releaseArm();return;}if(data.cmd==='jog_heartbeat'){let a=document.getElementById('speedMm'),b=document.getElementById('speedDeg');if(a.checkValidity()&&b.checkValidity())Object.assign(data,{speed_mm_s:Number(a.value),speed_deg_s:Number(b.value)});}else{let speeds=continuousSpeeds();if(!speeds){releaseArm();return;}Object.assign(data,speeds);}armControlSocket.send(JSON.stringify(data));return;}if(data.cmd==='preview'){let steps=jogSteps();if(!steps){releaseArm();return;}Object.assign(data,steps);}if(data.cmd==='teach_off')document.getElementById('armEvent').textContent='正在退出示教，等待正常反馈与控制器对齐…';try{let r=await fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),signal:options.signal});let d=await r.json();if(!d.ok){document.getElementById('armEvent').textContent=d.message;if(data.seq===holding)releaseArm();}}catch(e){if(e.name!=='AbortError'){document.getElementById('armEvent').textContent=String(e);if(data.seq===holding)releaseArm();}}}
function armAction(cmd){if(['stop','disable'].includes(cmd))stopSharedRecovery();if(armPreparation&&['stop','disable'].includes(cmd))cancelArmPreparation();else if(armPreparation){document.getElementById('prepareArmStatus').textContent='正在准备执行，请等待或点击停止运动';return;}armPost({cmd});}
let armPreparation=null;
function cancelArmPreparation(){if(armPreparation){armPreparation.abort();armPreparation=null;document.getElementById('prepareArmStatus').textContent='准备已取消';document.getElementById('prepareArm').disabled=false;}}
async function prepareArmExecution(){
 if(armPreparation)return;
 if(holding!==null||armData?.telemetry?.busy||armData?.telemetry?.holding){document.getElementById('prepareArmStatus').textContent='请先停止当前动作';return;}
 const flow=new AbortController();armPreparation=flow;document.getElementById('prepareArm').disabled=true;
 const note=text=>{if(!flow.signal.aborted)document.getElementById('prepareArmStatus').textContent=text;};
 async function request(path,data){
  if(flow.signal.aborted)throw Error('准备已取消');
  const timeout=new AbortController(),abort=()=>timeout.abort();flow.signal.addEventListener('abort',abort,{once:true});
  const timer=setTimeout(()=>timeout.abort(),5000);
  try{const response=await fetch(path,{method:data?'POST':'GET',cache:'no-store',headers:data?{'Content-Type':'application/json'}:{},body:data?JSON.stringify({...data,client:armClient}):undefined,signal:timeout.signal});if(!response.ok)throw Error('接口 HTTP '+response.status);const result=await response.json();if(data&&!result.ok)throw Error(result.message||'操作未提交');return result;}
  finally{clearTimeout(timer);flow.signal.removeEventListener('abort',abort);}
 }
 async function waitReady(label,predicate,seconds=25){
  note(label);const deadline=Date.now()+seconds*1000;
  while(Date.now()<deadline){const s=await request('/api/arm/status');if(flow.signal.aborted)throw Error('准备已取消');if(s.telemetry?.error)throw Error('机械臂故障码 '+s.telemetry.error);if(predicate(s))return s;if(label.startsWith('4/5')||label.startsWith('5/5')){const why=s.limit_recovery?.phase==='failed'?s.limit_recovery.message:s.jog_reason;note(label+' '+(why||'等待规划反馈'));if(why?.includes('起点超限')||s.limit_recovery?.phase==='failed')throw Error(why);}await new Promise(resolve=>setTimeout(resolve,350));}
  throw Error(label+'超时；请查看控制模式、服务及状态对齐提示');
 }
 try{
  let s=await request('/api/arm/status');
  if(!s.execution_ready&&(s.jog_reason?.includes('起点超限')||s.limit_recovery?.phase==='failed'))throw Error(s.limit_recovery?.phase==='failed'?s.limit_recovery.message:s.jog_reason);
  if(s.execution_ready){note('准备完成 · 当前已就绪');return;}
  if(!s.enable_service){note('1/5 启动机械臂驱动…');await request('/api/arm',{cmd:'driver'});}
  s=await waitReady('1/5 等待驱动与示教接口就绪…',s=>s.enable_service&&s.teach_service);
  if(s.teach_active||s.teach_pending||!s.control_mode_fresh||s.control_mode!==1){
  const teachSerial=s.teach_result_serial;
  note('2/5 退出示教，恢复轨迹控制…');await request('/api/arm',{cmd:'teach_off'});
  s=await waitReady('2/5 等待正常控制模式…',s=>{if(s.teach_result_serial!==teachSerial&&s.teach_result_ok===false)throw Error(s.event?.message||'退出示教失败');return s.teach_result_serial!==teachSerial&&s.teach_result_ok===true&&!s.teach_pending&&!s.teach_active&&s.control_mode_fresh&&s.control_mode===1;});
  }else{note('2/5 当前已是正常控制模式，保留现有对齐状态');}
  const enableSerial=s.enable_result_serial;
  note('3/5 使能机械臂…');await request('/api/arm',{cmd:'enable'});
  await waitReady('3/5 等待使能结果…',s=>s.enable_result_serial!==enableSerial&&s.enabled_result===true&&s.control_mode_fresh&&s.control_mode===1);
  s=await request('/api/arm/status');
  if(!s.telemetry?.moveit){note('4/5 启动规划服务…');await request('/api/arm',{cmd:'moveit'});}
  await waitReady('4/5 等待 MoveIt 服务…',s=>s.telemetry?.moveit,35);
  await waitReady('5/5 按当前位置对齐控制器…',s=>s.execution_ready,45);
  if(flow.signal.aborted)throw Error('准备已取消');note('准备完成 · 可执行直接控制或目标规划');
 }catch(e){if(!flow.signal.aborted)note('准备未完成：'+e.message);}
 finally{if(armPreparation===flow){armPreparation=null;document.getElementById('prepareArm').disabled=false;}}
}
window.addEventListener('pagehide',cancelArmPreparation);
function armPreview(){armPost({cmd:'preview',axis:0,direction:1,seq:++armSeq});}
function sendRelease(seq){let data={cmd:'jog_stop',client:armClient,seq};if(armControlReady&&armControlSocket&&armControlSocket.readyState===1)armControlSocket.send(JSON.stringify(data));fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),keepalive:true}).catch(()=>{});}
function releaseArm(){if(holding===null)return;let seq=holding,press=activePress;holding=null;activePress=null;if(press){press.abort.abort();press.button.classList.remove('press-active');press.button.setAttribute('aria-pressed','false');if(press.pointerId!==null&&press.button.hasPointerCapture(press.pointerId))press.button.releasePointerCapture(press.pointerId);}sendRelease(seq);setTimeout(()=>sendRelease(seq),150);setTimeout(()=>sendRelease(seq),400);}
function bindHoldButton(button,makeCommand){button.setAttribute('aria-pressed','false');function begin(pointerId,stamp){if(button.disabled||holding!==null)return;let command=makeCommand();if(!command)return;const seq=++armSeq,abort=new AbortController();holding=seq;activePress={button,pointerId,seq,abort,startedAt:stamp||performance.now()};button.classList.add('press-active');button.setAttribute('aria-pressed','true');if(pointerId!==null){try{button.setPointerCapture(pointerId);}catch(e){releaseArm();return;}}armPost({...command,seq,release_protocol:3},{signal:abort.signal});}
function finish(e){if(!activePress||activePress.button!==button)return;if(activePress.pointerId!==null&&e&&e.pointerId!==undefined&&e.pointerId!==activePress.pointerId)return;if(e&&e.timeStamp&&e.timeStamp<activePress.startedAt)return;releaseArm();}
button.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();begin(e.pointerId,e.timeStamp);};
button.onpointerup=finish;button.onpointercancel=finish;button.onlostpointercapture=finish;
button.oncontextmenu=e=>e.preventDefault();
button.onpointermove=e=>{if(activePress&&activePress.button===button&&activePress.pointerId===e.pointerId&&e.pointerType==='mouse'&&e.buttons===0)finish(e);};
button.onkeydown=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();if(!e.repeat)begin(null,e.timeStamp);}};button.onkeyup=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();finish(e);}};}
['X','Y','Z','Rx','Ry','Rz'].forEach((name,axis)=>{let row=document.createElement('div');row.style.margin='4px';[-1,1].forEach(direction=>{let b=document.createElement('button');b.textContent=name+(direction>0?' +':' −');b.className='armJog';b.disabled=true;
bindHoldButton(b,()=>({cmd:'jog_start',axis,direction}));row.appendChild(b);});document.getElementById('jogButtons').appendChild(row);});
window.addEventListener('blur',releaseArm);document.addEventListener('visibilitychange',()=>{if(document.hidden)releaseArm();});
function finishGlobalPointer(e){if(activePress&&activePress.pointerId===e.pointerId&&(!e.timeStamp||e.timeStamp>=activePress.startedAt))releaseArm();}
window.addEventListener('pointerup',finishGlobalPointer);window.addEventListener('pointercancel',finishGlobalPointer);window.addEventListener('pagehide',releaseArm);
window.addEventListener('keyup',e=>{if(e.key===' '||e.key==='Enter')releaseArm();});
document.head.insertAdjacentHTML('beforeend','<style>.armJog,.jointJog{touch-action:none;user-select:none;-webkit-user-select:none}button.press-active{background:#005bb5!important;color:white!important;box-shadow:0 0 0 3px rgba(0,113,227,.2)}</style>');
setInterval(()=>{if(holding!==null)armPost({cmd:'jog_heartbeat',seq:holding});},150);
const ac=document.getElementById('armCanvas'),ctx=ac.getContext('2d');
const meshCanvas=document.getElementById('armMeshCanvas'),gl=meshCanvas.getContext('webgl');
let meshProgram=null,meshItems=[];
function mm(a,b){return a.map((row,i)=>b[0].map((_,j)=>row.reduce((s,v,k)=>s+v*b[k][j],0)));}
function columnMatrix(m){return new Float32Array(m[0].flatMap((_,j)=>m.map(row=>row[j])));}
function shader(type,text){let s=gl.createShader(type);gl.shaderSource(s,text);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s;}
async function loadArmModel(){try{if(!gl)throw Error('浏览器不支持 WebGL');meshProgram=gl.createProgram();
gl.attachShader(meshProgram,shader(gl.VERTEX_SHADER,'attribute vec3 position; attribute vec3 normal; attribute vec3 color; uniform mat4 model; uniform mat4 camera; varying vec3 n; varying vec3 c; void main(){gl_Position=camera*model*vec4(position,1.0);n=mat3(model)*normal;c=color;}'));
gl.attachShader(meshProgram,shader(gl.FRAGMENT_SHADER,'precision mediump float; varying vec3 n; varying vec3 c; void main(){float light=0.35+0.65*abs(dot(normalize(n),normalize(vec3(0.4,-0.6,0.8))));gl_FragColor=vec4((vec3(0.10)+sqrt(max(c,vec3(0.0)))*0.8)*light,1.0);}'));
gl.linkProgram(meshProgram);if(!gl.getProgramParameter(meshProgram,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(meshProgram));
let manifest=await(await fetch('/api/arm/model')).json();if(manifest.error)throw Error(manifest.error);
let loaded=[];for(let offset=0;offset<manifest.visuals.length;offset+=2){let batch=await Promise.all(manifest.visuals.slice(offset,offset+2).map(async item=>{let r=await fetch('/api/arm/mesh/'+item.id);if(!r.ok)throw Error('网格加载失败 '+item.uri);let bytes=await r.arrayBuffer();let buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(bytes),gl.STATIC_DRAW);return {...item,buffer};}));loaded.push(...batch);document.getElementById('armModelStatus').textContent='模型加载 '+loaded.length+' / '+manifest.visuals.length;}
meshItems=loaded;document.getElementById('armModelStatus').textContent='已加载 '+loaded.length+' 个网格 · '+manifest.source;drawArm();
}catch(e){document.getElementById('armModelStatus').textContent='模型加载失败：'+e.message;}}
function drawMesh(){if(!gl||!meshProgram)return;gl.viewport(0,0,600,380);gl.clearColor(.961,.961,.969,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.enable(gl.DEPTH_TEST);gl.useProgram(meshProgram);let cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch),s=330*zoom;
let camera=[[cy*s/300,-sy*s/300,0,0],[-sy*sp*s/190,-cy*sp*s/190,cp*s/190,-110/190],[-sy*cp/4,-cy*cp/4,-sp/4,0],[0,0,0,1]];
gl.uniformMatrix4fv(gl.getUniformLocation(meshProgram,'camera'),false,columnMatrix(camera));
for(let item of meshItems){let t=armData&&armData.transforms&&armData.transforms[item.link];if(!t)continue;gl.uniformMatrix4fv(gl.getUniformLocation(meshProgram,'model'),false,columnMatrix(mm(t,item.matrix)));gl.bindBuffer(gl.ARRAY_BUFFER,item.buffer);
['position','normal','color'].forEach((name,i)=>{let a=gl.getAttribLocation(meshProgram,name);gl.enableVertexAttribArray(a);gl.vertexAttribPointer(a,3,gl.FLOAT,false,36,i*12);});gl.drawArrays(gl.TRIANGLES,0,item.vertices);}}
loadArmModel();
ac.onpointerdown=e=>{drag=[e.clientX,e.clientY];ac.setPointerCapture(e.pointerId);};
ac.onpointermove=e=>{if(drag){yaw+=(e.clientX-drag[0])*.01;pitch=Math.max(-1.4,Math.min(1.4,pitch+(e.clientY-drag[1])*.01));drag=[e.clientX,e.clientY];drawArm();}};ac.onpointerup=()=>drag=null;ac.onpointercancel=()=>drag=null;
ac.onwheel=e=>{e.preventDefault();zoom=Math.max(.3,Math.min(4,zoom*Math.exp(-e.deltaY*.001)));drawArm();};
function projectArm(p){let x=p[0]*Math.cos(yaw)-p[1]*Math.sin(yaw),y=p[0]*Math.sin(yaw)+p[1]*Math.cos(yaw);return [300+x*330*zoom,300-(p[2]*Math.cos(pitch)-y*Math.sin(pitch))*330*zoom];}
function tcpRpy(q){let [x,y,z,w]=q;return [Math.atan2(2*(w*x+y*z),1-2*(x*x+y*y)),Math.asin(Math.max(-1,Math.min(1,2*(w*y-z*x)))),Math.atan2(2*(w*z+x*y),1-2*(y*y+z*z))].map(v=>v*180/Math.PI);}
function lineArm(a,b,color,width){let u=projectArm(a),v=projectArm(b);ctx.strokeStyle=color;ctx.lineWidth=width;ctx.beginPath();ctx.moveTo(...u);ctx.lineTo(...v);ctx.stroke();}
function drawArm(){drawMesh();ctx.clearRect(0,0,600,380);lineArm([0,0,0],[.2,0,0],'#ff6868',3);lineArm([0,0,0],[0,.2,0],'#58dd92',3);lineArm([0,0,0],[0,0,.2],'#589cff',3);
if(armData){for(let i=1;i<trace.length;i++)lineArm(trace[i-1],trace[i],'#d18c00',2);}ctx.fillStyle='#6e6e73';ctx.font='12px sans-serif';ctx.fillText('基座坐标系 · 单位 m'+(armData&&!armData.telemetry.fresh?' · 反馈已过期':''),14,24);}
async function armRefresh(){if(armPollBusy)return;armPollBusy=true;const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),5000);try{let r=await fetch('/api/arm/status',{cache:'no-store',signal:controller.signal});if(!r.ok)throw Error('状态接口 HTTP '+r.status);armData=await r.json();armStatusAt=Date.now();let t=armData.telemetry||{};
document.getElementById('armState').textContent='反馈：'+(t.fresh?'在线':'离线/过期')+' ｜使能服务：'+(armData.enable_service?'就绪':'未就绪')+' ｜规划：'+(t.moveit?'就绪':'未就绪')+' ｜状态：'+(t.busy||'空闲')+' ｜故障码：'+(t.error??'--');
document.querySelectorAll('.armJog').forEach(b=>b.disabled=!!armPreparation||(holding!==null?(!activePress||activePress.button!==b):(!armData.jog_ready||!armControlReady)));
document.getElementById('previewButton').disabled=!!armData.teach_active||!!armData.teach_pending||!t.fresh;
document.getElementById('teachOn').disabled=!!armPreparation||!armData.teach_service||!!armData.teach_active||!!armData.teach_pending||!!t.busy||!!t.holding;
document.getElementById('teachOff').disabled=!!armPreparation||!armData.teach_service||!!armData.teach_pending;
document.getElementById('restoreMode').disabled=!!armPreparation||!armData.teach_service||!!armData.teach_pending||!!t.busy||!!t.holding;
document.getElementById('restoreMode').textContent=armData.teach_pending?'正在切换模式…':t.fresh&&!armData.teach_active&&armData.control_mode_fresh&&armData.control_mode===1?'普通控制 · 反馈已恢复':'退出示教 · 切回普通控制';
document.getElementById('armState').textContent+=' ｜控制模式：'+(armData.control_mode_fresh?armData.control_mode:'未知');
document.getElementById('prepareArm').disabled=!!armPreparation||holding!==null||!!t.busy||!!t.holding;
if(!armPreparation&&!armData.execution_ready)document.getElementById('prepareArmStatus').textContent='准备未完成：'+(armData.limit_recovery?.phase==='failed'?armData.limit_recovery.message:armData.jog_reason||(!t.moveit?'规划服务未就绪':'使能或执行条件尚未满足'));
const armPose=armData.saved_pose||{};
const poseActive=!!sharedRecovery.active||!!armPose.active;
const savedPose=armPose.active?armPose:sharedRecovery.active?sharedRecovery:lastPoseRoute==='direct'?armPose:sharedRecovery.pose_id?sharedRecovery:armPose;
for(const [poseId,c] of Object.entries(savedPoseControls)){
 const block=savedPoseBlock(poseId,armData),selected=(savedPose.pose_id||'recognition')===poseId;
 document.getElementById(c.button).disabled=savedPosePending||!!armPreparation||holding!==null||poseActive||!!sharedRecovery.unavailable||!!t.busy||!!t.holding||!!t.controller_active||!!t.stop_pending||!t.fresh||!!t.error||!!armData.teach_active||!!armData.teach_pending||!!block;
 document.getElementById(c.button).title=block;
 document.getElementById(c.speed).disabled=poseActive||savedPosePending;
 document.getElementById(c.status).textContent=block||(sharedRecoveryError?.pose_id===poseId?sharedRecoveryError.message:(selected&&savedPose.message?savedPose.message:(sharedRecovery.unavailable?'恢复服务暂不可用':!t.fresh?'等待正常机械臂反馈；示教中请先退出示教':armData.execution_ready?'已就绪：点击后从当前位置直接规划执行。':'点击后检查并按需恢复控制，再规划到目标。')));
 if(!poseActive&&!t.busy&&!t.controller_active&&!t.stop_pending&&armData.execution_ready&&selected&&savedPose.phase==='done')document.getElementById(c.status).textContent='已完成，可点击其他位置执行下一个动作。';
 if(!block&&selected)document.getElementById(c.status).textContent+=(savedPose.speed_deg_s?' · 输入 '+savedPose.speed_deg_s+'°/s':'')+(savedPose.duration_s?' · 规划 '+savedPose.duration_s+' 秒':'');
}
if(poseActive)document.querySelectorAll('.armJog,.jointJog,.jointPreview,#previewButton,#teachOn,#teachOff,#restoreMode,#prepareArm').forEach(b=>b.disabled=true);
document.getElementById('teachOff').textContent=armData.teach_pending?'模式切换中…':armData.teach_recovering?'正在恢复微调…':'退出示教 · 恢复微调';
document.getElementById('stepMm').disabled=document.getElementById('stepDeg').disabled=holding!==null;
if(armData.teach_active)document.getElementById('armState').textContent='模式：拖动示教 ｜ 页面微调暂停';
if(armData.teach_active)document.getElementById('tcpReadout').textContent='拖动示教中：模型跟随示教关节反馈';
document.getElementById('armBlock').textContent=armData.limit_recovery?.message&&['planning','executing','verifying','failed'].includes(armData.limit_recovery.phase)?armData.limit_recovery.message:armData.jog_reason?('直接控制暂不可用：'+armData.jog_reason):'直接控制已就绪';
if(!armControlReady)document.getElementById('armBlock').textContent='实时控制连接中，请稍候…';
if(t.p){document.getElementById('tcpReadout').textContent='TCP (mm)：'+t.p.map(v=>(v*1000).toFixed(1)).join(', ')+'\nRPY (°)：'+(t.q?.length===4?tcpRpy(t.q).map(v=>v.toFixed(1)).join(', '):'--')+'\n四元数：'+(t.q||[]).map(v=>v.toFixed(4)).join(', ');if(t.fresh&&(!trace.length||Math.hypot(...t.p.map((v,i)=>v-trace[trace.length-1][i]))>.001)){trace.push(t.p);if(trace.length>400)trace.shift();}}
document.getElementById('jointReadout').textContent=Object.entries(t.joints||{}).map(([k,v])=>k+': '+(v*180/Math.PI).toFixed(1)+'°').join(' · ');
if(armData.event&&armData.event.timestamp>lastArmEvent){let event=armData.event;lastArmEvent=event.timestamp;document.getElementById('armEvent').textContent=event.message||JSON.stringify(event);if(holding!==null&&event.seq===holding&&(event.type==='error'||event.ok===false||['stopped','rejected','cancelled'].includes(event.state)))releaseArm();}
if(!t.fresh&&holding!==null)releaseArm();try{drawArm();}catch(e){document.getElementById('armModelStatus').textContent='模型渲染异常：'+e.message;reportArmUiError(e);}}catch(e){armStatusAt=0;const pose=armData?.saved_pose;armData=null;document.querySelectorAll('.armJog,.jointJog,.jointPreview,#previewButton,#teachOn,#teachOff,#restoreMode,#prepareArm,#goValveRecognition,#goValveRotation,#goHandleHorizontal,#goHandleVertical,#goInitial').forEach(b=>b.disabled=true);releaseArm();if(pose?.active&&pose.client===armClient)fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'stop',client:armClient}),signal:AbortSignal.timeout(2000)}).catch(()=>{});document.getElementById('armState').textContent='连接中断 · 当前状态未知，等待重新连接';document.getElementById('prepareArmStatus').textContent='状态读取失败，原准备结果已失效';reportArmUiError(e);}finally{clearTimeout(timeout);armPollBusy=false;}}
connectArmControl();setInterval(armRefresh,500);armRefresh();try{drawArm();}catch(e){reportArmUiError(e);}
</script>
'''

ARM_HTML += SPEED_SETTINGS_HTML


def _handle_pose_cards():
    import json
    import math
    from .saved_pose import POSES
    from .initial_pose import load_initial_target
    try:
        initial_target=load_initial_target()
        initial_data=json.dumps({'name':'初始位置','joint_names':list(initial_target),'joint_rad':list(initial_target.values())},ensure_ascii=False)
    except (OSError,ValueError,TypeError):
        initial_data=json.dumps({'name':'初始位置','joint_names':[],'joint_rad':[]},ensure_ascii=False)
    cards=[]
    for key,prefix,stamp in [('handle_horizontal','handleHorizontal','2026-10-18 16:43:21'),
                             ('handle_vertical','handleVertical','2026-10-18 16:44:50')]:
        name,target=POSES[key]
        button='goHandleHorizontal' if key=='handle_horizontal' else 'goHandleVertical'
        data=json.dumps({'name':name,'joint_names':list(target),'joint_rad':list(target.values())},ensure_ascii=False)
        angles=''.join(f'<div><dt>J{i}</dt><dd style="margin:0">{math.degrees(q):.3f}°</dd></div>' for i,q in enumerate(target.values(),1))
        paired_note = ('<p class="hint">已与 <a href="/hm-motor">HM 电机旋转任务</a>配对；到位并停稳后自动载入绑定参数，仍需在电机页确认安全并手动点击执行。</p>' if key == 'handle_horizontal' else '')
        initial_control = (f'''<div class="toolbar" style="margin-top:12px"><label>初始位关节速度（°/s） <input id="initialSpeed" type="number" min="0" step="any" value="10" required style="width:110px"></label><button id="goInitial" onclick="goValveRecognitionPosition('initial')" disabled>一键机械臂回初始位置</button></div>
<p id="initialStatus" class="hint" role="status">使用已保存的初始位置；执行前请清空机械臂运动范围。</p>
<pre id="initialJointData" hidden>{initial_data}</pre>''' if key == 'handle_vertical' else '')
        cards.append(f'''<details id="{prefix}Position" open style="margin:18px 0;padding:16px;border:1px solid #e8e8ed;border-radius:14px;background:#fafafa">
<summary style="cursor:pointer;font-weight:600">{name}</summary>
<div class="toolbar" style="margin-top:12px"><label>关节速度（°/s） <input id="{prefix}Speed" type="number" min="0" step="any" value="30" required style="width:110px"></label><button id="{button}" onclick="goValveRecognitionPosition('{key}')" disabled>一键回到{name}</button></div>
<p id="{prefix}Status" class="hint" role="status">等待控制状态与记录位置检查…</p>
{paired_note}
{initial_control}
<p class="hint">已保存 · {stamp} · 以下为记录的七关节角度。</p>
<dl style="display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));gap:12px;margin:12px 0;font-size:13px">{angles}</dl>
<details><summary class="hint">查看完整关节数据（弧度）</summary><pre id="{prefix}Data" style="white-space:pre-wrap;overflow-wrap:anywhere">{data}</pre></details>
</details>''')
    return '\n'.join(cards)


ARM_HTML = ARM_HTML.replace('<div class="grid arm-layout">', _handle_pose_cards()+'\n<div class="grid arm-layout">', 1)

from .compact_pose_ui import compact_pose_layout
ARM_HTML = compact_pose_layout(ARM_HTML)
