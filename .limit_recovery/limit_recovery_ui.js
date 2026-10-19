
let lastArmUiError='';
function reportArmUiError(error){let message=String(error&&error.message||error);let box=document.getElementById('armBlock');if(box)box.textContent='页面状态更新失败：'+message;if(message===lastArmUiError)return;lastArmUiError=message;fetch('/api/ui-error',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message})}).catch(()=>{});}
window.addEventListener('error',e=>reportArmUiError(e.error||e.message));
window.addEventListener('unhandledrejection',e=>reportArmUiError(e.reason));
document.head.insertAdjacentHTML('beforeend','<style>.joint-panel{margin-top:24px;padding-top:22px;border-top:1px solid #e8e8ed}.joint-step-label{display:flex;align-items:center;justify-content:space-between;font-size:12px;color:#6e6e73;margin:14px 0}.joint-step-label input{width:85px;border:1px solid #d2d2d7;border-radius:10px;padding:8px;font:inherit;background:white}.joint-row{display:grid;grid-template-columns:30px 1fr 36px 36px 44px;align-items:center;gap:6px;padding:9px 0;border-bottom:1px solid #ededf0}.joint-row strong{font-size:12px}.joint-row .joint-value{font:12px ui-monospace,monospace;color:#424245}.joint-row small{display:block;font-size:9px;color:#86868b;margin-top:3px}.joint-row button{padding:9px 4px;border-radius:9px;font-size:13px;touch-action:none;user-select:none}</style>');
const armClient=crypto.randomUUID?crypto.randomUUID():String(Date.now())+Math.random();
let armSeq=0,holding=null,activePress=null,armData=null,lastArmEvent=0,yaw=.7,pitch=.4,zoom=1,drag=null,trace=[];
let armPollBusy=false,armStatusAt=0;
let savedPosePending=false,savedPoseSequence=null,savedPoseSelected='recognition';
const savedPoseControls={
 recognition:{button:'goValveRecognition',status:'valveRecognitionStatus',speed:'recognitionSpeedDeg',record:'valveRecognitionJointData'},
 rotation:{button:'goValveRotation',status:'valveRotationStatus',speed:'recognitionSpeedDeg',record:'valveRotationJointData'},
 handle_horizontal:{button:'goHandleHorizontal',status:'handleHorizontalStatus',speed:'recognitionSpeedDeg',record:'handleHorizontalData'},
 handle_vertical:{button:'goHandleVertical',status:'handleVerticalStatus',speed:'recognitionSpeedDeg',record:'handleVerticalData'},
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
 if(savedPosePending||armPreparation||holding!==null||!armData?.execution_ready||Date.now()-armStatusAt>1200)return;
 const controls=savedPoseControls[poseId];if(!controls)return;savedPoseSelected=poseId;
 const statusId=controls.status,block=savedPoseBlock(poseId,armData);
 if(block){document.getElementById(statusId).textContent=block;return;}
 savedPosePending=true;savedPoseSequence=++armSeq;
 Object.values(savedPoseControls).forEach(c=>document.getElementById(c.button).disabled=true);
 document.getElementById(statusId).textContent='正在提交记录位置规划…';
 try{const input=document.getElementById(controls.speed),speed=Number(input.value);if(!input.reportValidity()||!Number.isFinite(speed)||speed<=0)throw Error('关节速度必须大于零');await armPost({cmd:'saved_pose_move',pose_id:poseId,seq:savedPoseSequence,speed_deg_s:speed});}
 catch(e){document.getElementById(statusId).textContent=String(e.message||e);}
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
function armAction(cmd){if(armPreparation&&['stop','disable'].includes(cmd))cancelArmPreparation();else if(armPreparation){document.getElementById('prepareArmStatus').textContent='正在准备执行，请等待或点击停止运动';return;}armPost({cmd});}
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
  while(Date.now()<deadline){const s=await request('/api/arm/status');if(flow.signal.aborted)throw Error('准备已取消');if(s.telemetry?.error)throw Error('机械臂故障码 '+s.telemetry.error);if(predicate(s))return s;if(label.startsWith('5/5'))note(label+' '+(s.jog_reason||s.event?.message||'等待规划反馈'));await new Promise(resolve=>setTimeout(resolve,350));}
  throw Error(label+'超时；请查看控制模式、服务及状态对齐提示');
 }
 try{
  let s=await request('/api/arm/status');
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
function selectedJointStep(){let input=document.getElementById('jointStep');return input.reportValidity()?Number(input.value):null;}
for(let i=1;i<=7;i++){let name='joint'+i,row=document.createElement('div');row.className='joint-row';row.innerHTML='<strong>J'+i+'</strong><div><span class="joint-value" id="angle-'+name+'">--°</span><small id="limit-'+name+'">限位加载中</small></div>';
[-1,1].forEach(direction=>{let b=document.createElement('button');b.className='jointJog';b.textContent=direction>0?'+':'−';b.disabled=true;b.setAttribute('aria-label',name+(direction>0?' 增加':' 减小'));
bindHoldButton(b,()=>({cmd:'joint_start',joint:name,direction}));row.appendChild(b);});
let preview=document.createElement('button');preview.textContent='预览';preview.className='secondary jointPreview';preview.disabled=true;preview.onclick=()=>{let step=selectedJointStep();if(step!==null)armPost({cmd:'joint_preview',joint:name,direction:1,joint_step_deg:step,seq:++armSeq});};row.appendChild(preview);document.getElementById('jointControls').appendChild(row);}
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
document.querySelectorAll('.jointJog').forEach(b=>b.disabled=!!armPreparation||(holding!==null?(!activePress||activePress.button!==b):(!armData.joint_ready||!armControlReady)));
document.querySelectorAll('.jointPreview').forEach(b=>b.disabled=holding!==null||!armData.joint_ready);
document.getElementById('jointStep').disabled=holding!==null;
for(let i=1;i<=7;i++){let name='joint'+i,q=(t.joints||{})[name],limit=(armData.joint_limits_deg||{})[name];document.getElementById('angle-'+name).textContent=Number.isFinite(q)?(q*180/Math.PI).toFixed(2)+'°':'--°';if(limit)document.getElementById('limit-'+name).textContent=limit.map(v=>v.toFixed(1)+'°').join(' ～ ');}
document.getElementById('previewButton').disabled=!!armData.teach_active||!!armData.teach_pending||!t.fresh;
document.getElementById('teachOn').disabled=!!armPreparation||!armData.teach_service||!!armData.teach_active||!!armData.teach_pending||!!t.busy||!!t.holding;
document.getElementById('teachOff').disabled=!!armPreparation||!armData.teach_service||!!armData.teach_pending;
document.getElementById('restoreMode').disabled=!!armPreparation||!armData.teach_service||!!armData.teach_pending||!!t.busy||!!t.holding;
document.getElementById('restoreMode').textContent=armData.teach_pending?'正在切换模式…':t.fresh&&!armData.teach_active&&armData.control_mode_fresh&&armData.control_mode===1?'普通控制 · 反馈已恢复':'退出示教 · 切回普通控制';
document.getElementById('armState').textContent+=' ｜控制模式：'+(armData.control_mode_fresh?armData.control_mode:'未知');
document.getElementById('prepareArm').disabled=!!armPreparation||holding!==null||!!t.busy||!!t.holding;
const savedPose=armData.saved_pose||{};
for(const [poseId,c] of Object.entries(savedPoseControls)){
 const block=savedPoseBlock(poseId,armData),selected=(savedPose.pose_id||'recognition')===poseId;
 document.getElementById(c.button).disabled=savedPosePending||!!armPreparation||holding!==null||!!savedPose.active||!!t.busy||!!t.holding||!!t.controller_active||!armData.execution_ready||!!block;
 document.getElementById(c.button).title=block;
 document.getElementById(c.speed).disabled=!!savedPose.active||savedPosePending;
 document.getElementById(c.status).textContent=block||(selected&&savedPose.message?savedPose.message:(armData.execution_ready?'点击后规划并按填写的关节速度到位。':'请先点击“一键启动 · 准备执行”。'));
 if(!block&&selected)document.getElementById(c.status).textContent+=(savedPose.speed_deg_s?' · 输入 '+savedPose.speed_deg_s+'°/s':'')+(savedPose.duration_s?' · 规划 '+savedPose.duration_s+' 秒':'');
}
const selectedPreset=savedPoseControls[savedPose.active?savedPose.pose_id:savedPoseSelected]||savedPoseControls.recognition;document.getElementById('savedPoseCompactStatus').textContent=document.getElementById(selectedPreset.status).textContent;
if(savedPose.active)document.querySelectorAll('.armJog,.jointJog,.jointPreview,#previewButton,#teachOn,#teachOff,#restoreMode,#prepareArm').forEach(b=>b.disabled=true);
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
