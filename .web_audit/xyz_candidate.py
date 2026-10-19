XYZ_HTML = r'''
<section class="card" id="xyz-move" style="margin-top:24px">
<div class="arm-header"><h2>机械臂末端位置执行</h2><span>基座坐标 · 保持当前末端姿态</span></div>
<div class="step-settings" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr))">
<label>目标 X（mm）<input id="xyzDx" type="number" step=".1" required placeholder="读取当前末端位置"></label>
<label>目标 Y（mm）<input id="xyzDy" type="number" step=".1" required placeholder="读取当前末端位置"></label>
<label>目标 Z（mm）<input id="xyzDz" type="number" step=".1" required placeholder="读取当前末端位置"></label>
<label>平移速度（mm/s）<input id="xyzSpeed" type="number" min="0" step="any" value="5"></label></div>
<p class="hint">填写机械臂基座坐标系中的末端绝对位置（不是相机坐标）。从当前末端直线移动到目标，保持当前姿态；移动距离和时长由目标、速度及规划结果决定。实际速度受规划约束。执行前请在机械臂面板完成“一键启动 · 准备执行”。</p>
<div class="toolbar"><button id="xyzCurrent" class="secondary">读取当前末端位置</button><button id="xyzPrepare" class="secondary" onclick="prepareArmExecution()">准备执行</button><button id="xyzPreview" class="secondary">预览路径</button><button id="xyzExecute">一键执行到目标位置</button><button id="xyzStop" class="emergency">停止</button></div>
<p id="xyzReadiness" class="hint" role="status">正在读取执行条件…</p>
<p id="xyzMoveStatus" class="hint" role="status">填写末端目标位置和速度后执行。尚未发送运动指令。</p>
</section><script>
(()=>{
const e=id=>document.getElementById('xyz'+id),client='xyz-'+Date.now()+'-'+Math.random();let seq=0,pending=false,currentPosition=null,filled=false,dirty=false,lastStatusAt=0;
const status=t=>e('MoveStatus').textContent=t;
function xyzReadinessReason(d){
  const t=d.telemetry||{};
  if(!t.fresh)return '机械臂反馈过期或离线';
  if(t.busy||t.holding||t.controller_active)return '机械臂已有规划或运动正在进行';
  if(d.teach_active||d.teach_pending)return '请先退出拖动示教';
  if(!d.control_mode_fresh)return '控制模式反馈尚未就绪';
  if(d.control_mode!==1)return '请切回模式 1';
  if(d.enabled_result!==true)return '尚未确认使能成功，请点击“准备执行”';
  if(d.reseed_required)return '正在等待规划控制器与实际位置对齐';
  if(!t.moveit)return '规划服务尚未就绪';
  if(!t.arm_jog_ready)return t.arm_jog_reason||'规划起点未对齐';
  if(!d.execution_ready)return d.jog_reason||'轨迹执行控制器尚未就绪';
  return '';
}

async function post(data){const r=await fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,client}),signal:AbortSignal.timeout(3000)});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.message||'请求失败');return d;}
function fillCurrent(){if(!currentPosition){status('当前末端反馈不可用');return;}['Dx','Dy','Dz'].forEach((id,i)=>e(id).value=(currentPosition[i]*1000).toFixed(1));filled=true;dirty=false;status('已读取当前末端绝对位置，请修改目标后执行');}
['Dx','Dy','Dz'].forEach(id=>e(id).oninput=()=>{dirty=true;});e('Current').onclick=fillCurrent;
async function start(execute){if(pending)return;const inputs=['Dx','Dy','Dz','Speed'].map(e);if(inputs.some(i=>!i.reportValidity()))return;if(!currentPosition){status('请等待有效的当前末端反馈');return;}const target=inputs.slice(0,3).map(i=>Number(i.value));const speed=Number(inputs[3].value),distance=Math.hypot(...target.map((v,i)=>v-currentPosition[i]*1000));if(!Number.isFinite(speed)||speed<=0){status('速度必须大于零');return;}if(!Number.isFinite(distance)||distance<.01){status('目标与当前末端的距离必须大于零');return;}seq=Date.now();pending=true;e('Execute').disabled=e('Preview').disabled=true;status(execute?'正在规划到目标位置，检查通过后执行…':'正在预览目标路径，不执行运动…');try{await post({cmd:execute?'xyz_move':'xyz_preview',seq,coordinate_mode:'absolute',target_mm:target,speed_mm_s:speed});}catch(err){pending=false;status(err.message);}}
e('Execute').onclick=()=>start(true);e('Preview').onclick=()=>start(false);
e('Stop').onclick=()=>{post({cmd:'stop'}).then(()=>status('已请求停止，请核对实际反馈')).catch(err=>status(err.message));};
setInterval(()=>{if(pending&&!document.hidden&&Date.now()-lastStatusAt<1200)post({cmd:'xyz_heartbeat',seq}).catch(()=>{});},400);
async function poll(){try{const r=await fetch('/api/arm/status',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(!r.ok)throw Error('状态接口 HTTP '+r.status);const d=await r.json(),op=d.xyz_operation;lastStatusAt=Date.now();const p=d.telemetry?.p;currentPosition=d.telemetry?.fresh&&Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)?p:null;if(currentPosition&&!filled&&!dirty)fillCurrent();e('Current').disabled=pending||!currentPosition;if(op?.seq===seq){status((op.message||op.phase)+(op.speed_mm_s?' · 输入速度 '+op.speed_mm_s+' mm/s':''));if(['done','failed','stopped','preview'].includes(op.phase))pending=false;}if(d.event?.seq===seq&&d.event?.type==='error'){pending=false;status(d.event.message);}const blocked=xyzReadinessReason(d);e('Readiness').textContent=blocked?'执行暂不可用：'+blocked:'机械臂已就绪，可以一键执行到目标位置';e('Execute').disabled=pending||!!blocked;e('Prepare').disabled=pending;e('Preview').disabled=pending||!d.telemetry?.fresh;if(pending&&document.hidden)post({cmd:'stop'}).catch(()=>{});}catch(err){lastStatusAt=0;currentPosition=null;e('Current').disabled=true;if(pending)post({cmd:'stop'}).catch(()=>{});e('Execute').disabled=e('Preview').disabled=true;e('Readiness').textContent='无法读取机械臂状态，请检查 Web 连接';if(pending)status('反馈读取失败；心跳丢失时系统会请求停止');}setTimeout(poll,500);}poll();
window.addEventListener('pagehide',()=>{if(pending)fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'stop',client}),keepalive:true}).catch(()=>{});});
})();
</script>'''
