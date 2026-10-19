WORKFLOW_HTML = r'''
<section class="card" id="valve-workflow" style="margin-top:28px">
<div class="arm-header"><h2>点位阀门作业</h2><span>导航到达 · 视觉定位 · 机械臂 · 手轮</span></div>
<p id="wfPoint">先在“底盘导航”选择地图和点位。</p>
<label class="hint"><input id="wfStationary" type="checkbox"> 已在现场确认底盘停稳，手轮周围可以操作</label>
<label class="hint" style="display:block"><input id="wfCleared" type="checkbox"> 已松开手轮并退出接触区域，可以恢复底盘移动</label>
<div class="toolbar" style="margin:12px 0"><button id="wfPrepare">核对到达并读取阀门 XYZ</button><button id="wfStop" class="emergency">停止阀门作业</button><button id="wfFinish" class="secondary">结束作业</button></div>
<p id="wfState" class="hint" role="status">等待选择作业点位</p>
<pre id="wfVision">视觉坐标尚未读取。相机 XYZ 不会直接当成机械臂坐标。</pre>
<div class="grid" style="margin-top:18px"><div>
<h2>示教接近、夹持和退出</h2><p class="hint">使用上方机械臂微调或拖动示教，停稳后记录。每段位移最多 50 mm、姿态变化最多 15°；较远路径需分段记录。夹爪每段开合最多 5 mm。</p>
<input id="wfLabel" placeholder="动作名称：接近／夹持／退出" style="padding:10px;width:100%;border:1px solid #ddd;border-radius:10px">
<div class="toolbar" style="margin:12px 0"><button id="wfCapture" class="secondary">记录当前 TCP 位置</button><button id="wfGripCapture" class="secondary">记录当前夹爪开口</button><button id="wfClear" class="stop">清空该点位动作</button></div>
<div class="toolbar"><button id="wfGripOpen" class="secondary">夹爪张开 1 mm</button><button id="wfGripClose" class="secondary">夹爪闭合 1 mm</button></div>
<select id="wfSteps" aria-label="选择示教动作" style="width:100%;padding:10px"></select>
<div class="toolbar" style="margin-top:12px"><button id="wfPreview" class="secondary">预览所选动作</button><button id="wfStep">执行所选动作</button></div>
<p class="hint">执行经过真实 MoveIt 规划、起点偏差检查和末端到位核验。夹爪力度沿用当前低力度限制。</p>
</div><div>
<h2>分段转动手轮</h2><button id="wfCenter" class="secondary">记录当前 TCP 为手轮中心</button>
<p id="wfCenterState" class="hint">先把 TCP 对到实际手轮中心再记录，然后退出中心并抓住轮缘。轴向使用机械臂基座坐标。</p>
<div class="toolbar"><label>轴 X <input id="wfAx" type="number" step=".1" style="width:65px"></label><label>Y <input id="wfAy" type="number" step=".1" style="width:65px"></label><label>Z <input id="wfAz" type="number" step=".1" style="width:65px"></label></div>
<div class="toolbar" style="margin-top:10px"><select id="wfDirection" aria-label="开阀方向"><option value="">选择已确认的开阀方向</option value="1">绕所设轴正向</option><option value="-1">绕所设轴反向</option></select><label>每段 ° <input id="wfDegrees" type="number" min=".2" max="5" step=".2" value="2" style="width:65px"></label></div>
<p><label class="hint">受阻力矩增量阈值 Nm <input id="wfTorque" type="number" min=".01" step=".01" placeholder="现场标定" style="width:100px"></label></p>
<label class="hint"><input id="wfCalibrated" type="checkbox"> 已确认中心、轴向、方向、抓握方式及力矩阈值</label>
<div class="toolbar" style="margin-top:12px"><button id="wfConfig" class="secondary">保存手轮参数</button><button id="wfTurn">转动一段</button><button id="wfContinuous">持续分段开阀</button></div>
<p class="hint">累计末端转角不限（手轮实际角度尚未独立测量）；关节限位、负载增量、无运动进展、反馈过期或页面心跳中断时停止。受阻不等于阀门已开，重新抓握需人工处理。</p>
</div></div><pre id="wfFeedback">等待实际关节力矩和夹爪反馈</pre>
</section>
<script>
(()=>{
const w=id=>document.getElementById('wf'+id);let selection=null,active=false,phase='idle',profile=null,loadedKey=null,configurationKey=null;
const log=t=>w('State').textContent=t;
async function request(data){let timer;const job=(async()=>{const r=await fetch('/api/valve/workflow',data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{cache:'no-store'});const d=await r.json();if(!d.ok)throw Error(d.message||'作业请求失败');return d;})();try{return await Promise.race([job,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('作业请求超时，请先检查实际状态')),20000);})]);}finally{clearTimeout(timer);}}
function display(d){active=d.active;phase=d.phase;profile=d.profile;log(d.message+' · 累计末端转角 '+Number(d.total_degrees||0).toFixed(1)+'°');
if(active)w('Cleared').checked=false;
if(d.vision){const p=d.vision;w('Vision').textContent=`相机坐标系 ${p.frame_id}\nX ${(p.x*1000).toFixed(1)} / Y ${(p.y*1000).toFixed(1)} / Z ${(p.z*1000).toFixed(1)} mm\n最新样本 ${p.latest_age_s.toFixed(2)} s 前；有效 ${p.valid_samples} 帧`;}
const config=JSON.stringify([profile?.map_id,profile?.waypoint_id,profile?.axis,profile?.step_deg,profile?.direction,profile?.torque_limit_nm,profile?.calibrated]);if(profile&&config!==configurationKey){configurationKey=config;['Ax','Ay','Az'].forEach((id,i)=>w(id).value=profile.axis?.[i]??'');w('Degrees').value=profile.step_deg??2;w('Direction').value=profile.direction??'';w('Torque').value=profile.torque_limit_nm??'';w('Calibrated').checked=!!profile.calibrated;}
const key=JSON.stringify(profile?.steps||[]);if(key!==loadedKey){loadedKey=key;w('Steps').replaceChildren();(profile?.steps||[]).forEach((s,i)=>{const o=document.createElement('option');o.value=i;o.textContent=`${i+1}. ${s.label} · ${s.type==='move'?'TCP 位置':'夹爪开口 '+s.target_mm.toFixed(1)+' mm'}`;w('Steps').append(o);});}
w('CenterState').textContent=profile?.center?'基座系手轮中心：'+profile.center.map(v=>(v*1000).toFixed(1)).join(' / ')+' mm':'尚未示教手轮中心；不能自动转动';
const arm=d.arm||{};w('Feedback').textContent=JSON.stringify({反馈新鲜:arm.fresh,机械臂故障码:arm.error,执行就绪:arm.execution_ready,关节力矩:arm.effort_nm,力矩有效:arm.effort_valid,夹爪:arm.gripper},null,2);
for(const id of ['Prepare','Capture','GripCapture','GripOpen','GripClose','Clear','Center','Config','Preview','Step','Turn','Continuous','Finish'])w(id).disabled=!!active||((id!=='Prepare'&&id!=='Finish')&&(!profile||!d.prepared));
if(profile&&selection&&(profile.map_id!==selection.map_id||profile.waypoint_id!==selection.waypoint_id)){for(const id of ['Capture','GripCapture','GripOpen','GripClose','Clear','Center','Config','Preview','Step','Turn','Continuous'])w(id).disabled=true;}
for(const id of ['Step','Turn','GripOpen','GripClose'])if(!arm.execution_ready)w(id).disabled=true;
w('Continuous').disabled=!!active||(profile&&selection&&(profile.map_id!==selection.map_id||profile.waypoint_id!==selection.waypoint_id))||!d.prepared||phase!=='ready'||!profile?.calibrated||!profile?.torque_limit_nm||!profile?.torque_reference||!arm.effort_valid||!arm.execution_ready;
}
async function command(data){try{display(await request({...selection,speed_mm_s:Number(document.getElementById('speedMm').value),speed_deg_s:Number(document.getElementById('speedDeg').value),...data}));}catch(e){log(e.message);}}
document.addEventListener('chassis-selection',e=>{selection=e.detail;w('Point').textContent=`作业点位：${selection.name||selection.waypoint_id} · 地图 ${selection.map_id} / 点位 ${selection.waypoint_id}`;w('Stationary').checked=false;});
w('Prepare').onclick=()=>selection?command({cmd:'prepare',...selection,stationary_confirmed:w('Stationary').checked}):log('请先在底盘导航选择点位');
w('Stop').onclick=()=>command({cmd:'stop'});w('Finish').onclick=()=>command({cmd:'finish',retreated_confirmed:w('Cleared').checked});
w('Capture').onclick=()=>command({cmd:'capture',kind:'move',label:w('Label').value||'TCP 位置'});
w('GripCapture').onclick=()=>command({cmd:'capture',kind:'gripper',label:w('Label').value||'夹爪开口'});
w('GripOpen').onclick=()=>command({cmd:'grip_adjust',delta_mm:1});w('GripClose').onclick=()=>command({cmd:'grip_adjust',delta_mm:-1});
w('Center').onclick=()=>command({cmd:'capture',kind:'center'});
w('Clear').onclick=()=>{if(confirm('清空当前点位已记录的动作？'))command({cmd:'clear'});};
w('Config').onclick=()=>command({cmd:'configure',axis:['Ax','Ay','Az'].map(id=>Number(w(id).value)),direction:Number(w('Direction').value),step_deg:Number(w('Degrees').value),torque_limit_nm:w('Torque').value,calibrated:w('Calibrated').checked});
w('Preview').onclick=()=>command({cmd:'preview',index:Number(w('Steps').value)});w('Step').onclick=()=>command({cmd:'step',index:Number(w('Steps').value)});
w('Turn').onclick=()=>command({cmd:'turn'});w('Continuous').onclick=()=>command({cmd:'continuous'});
async function poll(){try{display(await request());}catch(e){log(e.message);}setTimeout(poll,1000);}poll();
setInterval(()=>{if(active&&!document.hidden)request({cmd:'heartbeat'}).catch(()=>{});},500);
window.addEventListener('pagehide',()=>{if(active)fetch('/api/valve/workflow',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'stop'}),keepalive:true}).catch(()=>{});});
})();
</script>
'''
