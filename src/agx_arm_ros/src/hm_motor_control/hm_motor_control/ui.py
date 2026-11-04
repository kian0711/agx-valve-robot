HTML = r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>HM 电机 / 阀门操作 · can2</title>
<style>*{box-sizing:border-box}body{font:15px/1.6 system-ui,sans-serif;background:#f5f5f7;color:#202124;margin:0}main{max-width:980px;margin:auto;padding:24px}h1{font-size:26px}h2{font-size:18px;margin:0 0 14px}.card{background:white;border:1px solid #e5e5e9;border-radius:16px;padding:20px;margin:16px 0}.row{display:flex;gap:12px;flex-wrap:wrap;align-items:center}label{display:flex;flex-direction:column;font-size:13px;gap:4px}input,select{padding:9px;border:1px solid #ccc;border-radius:8px;max-width:150px}button,a.button{background:#007aff;color:white;border:0;border-radius:9px;padding:11px 16px;cursor:pointer;text-decoration:none}button:disabled{background:#ddd;color:#777;cursor:default}.secondary{background:#eee;color:#333}.stop{background:#b91c1c}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f6f6f8;padding:12px;border-radius:9px;font-size:12px}.hint{color:#666;font-size:13px}.status{padding:12px;background:#eef4ff;border-radius:9px}.feedback{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:8px}.feedback div{padding:10px;background:#f6f6f8;border-radius:8px}input[type=checkbox]{width:auto}label.check{flex-direction:row;align-items:center}a{color:#007aff}</style></head>
<body><main><a href="/">← 返回控制台</a><h1>HM 电机 / 阀门操作 <small>can2</small></h1><p class="hint">独立电机功能包 · HM V1.06 · 不占用机械臂 can0</p><div id="message" class="status" role="status">正在读取服务状态…</div>
<section class="card"><h2>1. 连接与参数</h2><div class="row"><label>电机 ID<input id="motorId" type="number" min="1" max="15" step="1" value="1"></label><label>反馈主机 ID<input id="masterId" type="number" min="0" max="2046" step="1" value="0"></label><button id="connect" onclick="connect()">连接 can2（仅监听）</button><button class="secondary" onclick="disconnect()">断开</button><button id="query" onclick="send('query')">查询状态</button><button id="read" onclick="send('read_parameters')">读取电机参数</button></div><p id="link" class="hint">读取 CAN 状态…</p><p id="motorHealth" class="status" role="status">正在确认电机回包…</p><p class="hint">进入页面后自动建立只读连接；收到电机实时反馈后才读取参数。使能和旋转仍需手动点击。经典 CAN，1 Mbps。连接不会使能。反馈只携带 ID 低 4 位，本版调试限定 ID 1–15，避免误认电机。首次控制前读取 can_id、can_master、p_max、v_max、t_max；不猜测电机型号或 G36 手册笔误。</p><pre id="parameters">尚未读取参数</pre></section>
<section class="card"><h2>2. 实时反馈</h2><div id="feedback" class="feedback">尚无反馈</div><p id="readiness" class="hint"></p></section>
<section class="card"><h2>3. 使能与旋转任务</h2><label class="check"><input id="safe" type="checkbox">电机空间安全，已托住可能坠落的负载，实体急停可用</label><div class="row" style="margin:14px 0"><button id="enable" onclick="send('enable')">使能（不启动目标运动）</button><button class="stop" onclick="send('stop')">停止 / 待机 · 释放力矩</button></div>
<h2>旋转与阀门任务</h2>
<div class="row" style="margin-bottom:10px"><label class="check"><input id="handlePair" type="checkbox" onchange="pairToggle()" disabled>到按把手位置后使用绑定参数（仍需手动执行）</label><span id="handlePairState" class="hint">等待机械臂位置核对</span></div>
<div class="row">
<label>停止方式<select id="finishMode" onchange="jobFields()"><option value="time">按时间旋转</option><option value="turns" selected>按实际圈数旋转</option><option value="valve">阀门 · 达到扭矩停止</option></select></label>
<label>方向<select id="direction"><option value="positive">正转</option><option value="negative">反转</option></select></label>
<label>设定转速 rpm<input id="jobRpm" type="number" min="0.1" step="0.1" required value="10"><span id="rpmLimit" class="hint">最大转速：等待读取电机参数</span></label>
<label><span id="timeLabel">旋转时间（秒）</span><input id="jobSeconds" type="number" min="0.1" max="600" step="0.1" required value="120"></label>
<label><span id="turnLabel">目标圈数</span><input id="jobTurns" type="number" min="0.001" max="1000" step="0.001" required value="5.001"></label>
<label>停止扭矩 |Nm|<input id="jobTorque" type="number" min="0.001" step="0.001" placeholder="按阀门额定值填写" required value="20.001"></label>
<label>速度环 Kd<input id="jobKd" type="number" min="0.001" max="5" step="0.001" required value="2.001"></label></div>
<div class="row" style="margin-top:14px"><button id="runJob" onclick="runJob()">执行旋转任务</button><button class="stop" onclick="send('stop')">立即停止 / 待机</button></div>
<p class="hint">低速自动补偿：从零逐步增加力矩补偿（最高 2 Nm，且不超过停止阈值的 80%），保留无转动停机。按圈数运行时最长时间不能短于理论耗时。圈数按减速器输出轴实际反馈累计；转速是指令值，实际值可能随负载变化。所有任务达到停止扭矩均会停止，阀门模式另设最大圈数和最长时间。停止扭矩不是驱动器的硬件扭矩上限，采样和减速会产生超调，请按阀门允许负载填写。停止后释放力矩，不保持阀门位置。</p>
<div id="jobProgress" class="status" role="status">尚未执行旋转任务</div>
<p class="hint">请保持本页面在前台。页面关闭、切到后台或控制心跳中断时停止；刷新后不会自动续跑。</p>
<details style="margin-top:20px"><summary>高级调试：位置 / 速度 / 扭矩</summary>
<div class="row"><label>模式<select id="mode"><option value="position">位置（斜坡）</option><option value="velocity">速度</option><option value="torque">扭矩</option></select></label><label>位置 rad<input id="position" type="number" step=".01" value="0"></label><label>速度 rad/s<input id="velocity" type="number" step=".01" value="0"></label><label>扭矩 Nm<input id="torque" type="number" step=".01" value="0"></label><label>Kp<input id="kp" type="number" min="0" max="500" step=".1" value="5"></label><label>Kd<input id="kd" type="number" min="0" max="5" step=".1" value=".5"></label><label>位置斜坡 rad/s<input id="ramp" type="number" min=".001" step=".01" value=".2"></label><label>调试时长 s<input id="duration" type="number" min=".1" max="120" step=".1" value="3"></label></div>
<div class="row" style="margin-top:16px"><button class="secondary" id="current" onclick="copyPosition()">填入当前位置</button><button id="start" onclick="start()">执行本次调试</button></div><p class="hint">位置模式：Kp/Kd 非零，速度及前馈扭矩置零，按斜坡速度靠近目标。速度模式：Kp=0、Kd&gt;0、扭矩=0。扭矩模式：Kp=Kd=0。数值按实际电机映射范围核验。保持页面在前台；反馈、心跳中断或故障时进入待机。停止会释放力矩，不等同于保持位置。</p></details></section>
<section class="card"><h2>4. 维护与报文</h2><div class="row"><button class="secondary" onclick="maintenance('clear_error')">清除故障</button><button class="secondary" onclick="maintenance('zero')">当前输出轴置零</button></div><p class="hint">需先待机。置零会改变零点，只有确认实际位置后执行；不自动写入或保存其他电机参数。反馈第 6/7 字节按手册示例解析为 MOS/转子温度，未冒充电压。</p><pre id="log">暂无报文</pre></section></main>
<script>
const client=typeof crypto.randomUUID==='function'?crypto.randomUUID():'hm-'+Date.now()+'-'+Math.random().toString(36).slice(2),e=id=>document.getElementById(id);let state=null,pending=false,autoPreparing=false,autoRetryAt=0,manualDisconnect=false,heartbeatBusy=false;
let heartbeatWanted=false,controlRevision=0,statusSequence=0,appliedStatusSequence=0;
function adoptControl(s){heartbeatWanted=!!s?.enable_requested&&s.control_owner===client;}
function motorFresh(s){return !!s?.feedback&&Number.isFinite(s.feedback_age_s)&&s.feedback_age_s<.8;}
function renderMotorHealth(s){
 const health=e('motorHealth'),fresh=motorFresh(s);
 if(!s?.connected)health.textContent='can2 尚未打开；连接仅建立监听，不会使能电机。';
 else if(!fresh)health.textContent='can2 监听已打开，但没有收到电机实时回包。参数读取和使能已锁定；请检查电机控制器供电、PCAN B 通道及 CAN 接线。';
 else if(s.parameters_reading)health.textContent='已收到电机回包，正在读取参数…';
 else if(!s.mapping_ready)health.textContent='已收到电机回包，但参数尚未核对；保持待机。';
 else health.textContent='电机实时反馈和参数均正常；使能仍需手动确认。';
 health.style.background=fresh&&s.mapping_ready?'#e8f7ed':'#fff1ed';
}
async function heartbeat(){
 if(heartbeatBusy||!heartbeatWanted||document.hidden)return;
 heartbeatBusy=true;const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),650);
 try{const r=await fetch('/api/hm-motor/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'heartbeat',client}),signal:abort.signal,cache:'no-store'});await r.json();}
 catch{}finally{clearTimeout(timer);heartbeatBusy=false;}
}
let pairReady=false,pairSeenAt=0,pairLoaded=false,pairedJobRunning=false,handleProfile=null;
const pairFields=['finishMode','direction','jobRpm','jobSeconds','jobTurns','jobTorque','jobKd'];
function lockPairFields(locked){for(const id of pairFields)e(id).disabled=locked;if(!locked)jobFields();}
function applyHandleProfile(p){e('finishMode').value=p.finish_mode;e('direction').value=p.direction;e('jobRpm').value=p.rpm;e('jobSeconds').value=p.duration_s;e('jobTurns').value=p.turns;e('jobTorque').value=p.torque_stop_nm;e('jobKd').value=p.kd;jobFields();}
function pairToggle(){const box=e('handlePair');if(box.checked&&!pairReady){box.checked=false;return;}if(box.checked){applyHandleProfile(handleProfile);lockPairFields(true)}else lockPairFields(false);}
async function refreshHandlePair(){try{const r=await fetch('/api/hm-motor/handle-profile',{cache:'no-store'}),d=await r.json();if(!r.ok||!d.ok)throw Error(d.message||'配对状态不可用');if(d.ready){if(!pairSeenAt)pairSeenAt=performance.now();if(performance.now()-pairSeenAt<800){e('handlePairState').textContent='检测到按把手位置，等待停稳…';return;}pairReady=true;handleProfile=d.profile;e('handlePair').disabled=false;if(!pairLoaded){pairLoaded=true;e('handlePair').checked=true;applyHandleProfile(handleProfile);lockPairFields(true)}e('handlePairState').textContent=e('handlePair').checked?'已到位：绑定参数已加载，点击执行才启动电机':'已到位：可勾选绑定参数';return}pairSeenAt=0;pairReady=false;pairLoaded=false;e('handlePair').checked=false;e('handlePair').disabled=true;lockPairFields(false);e('handlePairState').textContent=d.message||'机械臂不在按把手位置';if(pairedJobRunning){pairedJobRunning=false;await send('stop');message('机械臂离开按把手位置，已请求电机待机')}}catch(err){pairSeenAt=0;pairReady=false;pairLoaded=false;e('handlePair').checked=false;e('handlePair').disabled=true;lockPairFields(false);e('handlePairState').textContent='配对检查不可用：'+err.message;if(pairedJobRunning){pairedJobRunning=false;await send('stop')}}}

function message(s){e('message').textContent=s;}
async function send(cmd,extra={}){if(cmd==='heartbeat'){await heartbeat();return true;}if(cmd==='stop'||cmd==='disconnect'){heartbeatWanted=false;controlRevision++;}try{const r=await fetch('/api/hm-motor/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd,client,site_safe:e('safe').checked,...extra})});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.message);controlRevision++;if(d.data){state=d.data;adoptControl(state);}if(heartbeatWanted)void heartbeat();message(cmd==='stop'?'已发送待机请求，请确认电机已停止':cmd==='read_parameters'?'参数查询已发送，等待电机回复':cmd==='connect'||cmd==='reconnect'?'can2 监听已打开，等待电机回包':'请求已接受：'+cmd);void refresh();return true;}catch(err){message(err.message);return false;}}
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function connect(){
 if(autoPreparing)return;
 manualDisconnect=false;autoPreparing=true;autoRetryAt=performance.now()+10000;e('connect').disabled=true;
 try{
  for(let attempt=1;attempt<=3;attempt++){
   if(document.hidden){message('页面已进入后台，已停止重连');return;}
   await refresh();
   if(state?.enable_requested||state?.active){message('电机正在使能或运行，请先停止并确认停稳');return;}
   message(`连接尝试 ${attempt}/3：正在打开 can2 监听…`);
   const cmd=state?.connected?'reconnect':'connect';
   if(!await send(cmd,{channel:'can2',motor_id:Number(e('motorId').value),master_id:Number(e('masterId').value)}))continue;
   let deadline=performance.now()+4000,responding=false;
   while(performance.now()<deadline&&!document.hidden){
    await refresh();if(state?.feedback&&state.feedback_age_s<.8){responding=true;break;}await pause(500);
   }
   if(!responding)continue;
   if(!state.mapping_ready&&!state.parameters_reading&&!await send('read_parameters'))continue;
   deadline=performance.now()+9000;
   while(performance.now()<deadline&&!document.hidden){
    await refresh();
    if(state?.mapping_ready&&!state.parameters_reading&&state.feedback&&state.feedback_age_s<.8){message('电机反馈正常，参数已核对；保持待机，需手动使能');return;}
    if(state&&!state.parameters_reading&&!state.mapping_ready)break;
    await pause(500);
   }
  }
  message('3 次连接仍未收到完整反馈；请检查电机供电、PCAN B 通道、CAN 高低线和 1 Mbps 后再次点击重连');
 }finally{autoPreparing=false;await refresh();}
}
async function disconnect(){manualDisconnect=true;await send('disconnect');}
async function prepareConnection(s){if(autoPreparing||manualDisconnect||document.hidden||s.enable_requested||s.active||performance.now()<autoRetryAt||s.connected&&s.mapping_ready)return;autoPreparing=true;autoRetryAt=performance.now()+5000;try{if(!s.connected){message('正在打开 can2 只读监听…');await send('connect',{channel:'can2',motor_id:Number(e('motorId').value),master_id:Number(e('masterId').value)});}else if(motorFresh(s)&&!s.parameters_reading)await send('read_parameters');}finally{autoPreparing=false;}}
async function start(){if(pending)return;const ids=['position','velocity','torque','kp','kd','ramp','duration'];if(ids.some(id=>!e(id).reportValidity()))return;pending=true;try{await send('start',{mode:e('mode').value,position_rad:Number(e('position').value),velocity_rad_s:Number(e('velocity').value),torque_nm:Number(e('torque').value),kp:Number(e('kp').value),kd:Number(e('kd').value),ramp_speed_rad_s:Number(e('ramp').value),duration_s:Number(e('duration').value)});}finally{pending=false;}}
function jobFields(){const m=e('finishMode').value;e('jobTurns').disabled=m==='time';e('timeLabel').textContent=m==='time'?'旋转时间（秒）':'最长时间（秒）';e('turnLabel').textContent=m==='valve'?'最大圈数':'目标圈数';}
async function runJob(){if(pending)return;pending=true;try{if(e('handlePair').checked){const r=await fetch('/api/hm-motor/handle-profile',{cache:'no-store'}),d=await r.json();if(!r.ok||!d.ok||!d.ready||!pairReady)throw Error(d.message||'机械臂未到按把手位置');if(await send('run_operation',{paired_pose:'handle_horizontal'}))pairedJobRunning=true;}else{const ids=['jobRpm','jobSeconds','jobTurns','jobTorque','jobKd'];if(ids.some(id=>!e(id).reportValidity()))return;await send('run_operation',{finish_mode:e('finishMode').value,direction:e('direction').value,rpm:Number(e('jobRpm').value),duration_s:Number(e('jobSeconds').value),turns:Number(e('jobTurns').value),torque_stop_nm:Number(e('jobTorque').value),kd:Number(e('jobKd').value)});}}catch(err){message(err.message)}finally{pending=false;}}
function showJob(s){const j=s.operation;if(pairedJobRunning&&j&&!j.running)pairedJobRunning=false;e('runJob').disabled=!s.enable_requested||s.control_owner!==client||s.active||s.parameters_reading||!s.feedback?.enabled||s.feedback_age_s>=.8||!!s.feedback?.error;if(s.enable_requested&&!s.active&&!j?.running){e('jobProgress').textContent='电机已使能，等待执行旋转任务';return;}if(!j){e('jobProgress').textContent=s.last_stop_reason?'停止原因：'+s.last_stop_reason:'尚未执行旋转任务';return;}e('jobProgress').textContent=`${j.running?'运行中':'已停止'} · ${j.elapsed_s.toFixed(1)} 秒 · 实际 ${j.actual_turns.toFixed(3)} 圈 · 实测 ${j.actual_rpm.toFixed(2)} rpm · 峰值扭矩 ${j.peak_torque_nm.toFixed(3)} Nm${j.stop_reason?' · 停止原因：'+j.stop_reason:''}`;}
function showRpmLimit(s){const r=s.registers||{},v=r.v_max,p=r.p_max;if(s.mapping_ready&&Number.isFinite(v)&&v>0&&Number.isFinite(p)&&p>0){const max=Math.floor(Math.min(v,p/1.6)*60/(2*Math.PI)*10)/10;e('jobRpm').max=String(max);e('rpmLimit').textContent=`本任务最大 ${max.toFixed(1)} rpm（转/分）`;e('rpmLimit').title='根据电机参数和反馈计圈范围计算的软件上限；不代表电机额定转速或阀门允许转速。';}else{e('jobRpm').removeAttribute('max');e('rpmLimit').textContent='最大转速：等待读取电机参数';}}
function copyPosition(){const p=state?.feedback?.position_rad;if(Number.isFinite(p))e('position').value=p.toFixed(5);}
async function maintenance(cmd){const text=cmd==='zero'?'将当前输出轴位置设为零点？请确认已待机且实际零点正确。':'发送清除故障请求？请先排除故障原因。';if(confirm(text))await send(cmd,{confirmed:true});}
function value(v,unit=''){return Number.isFinite(v)?v.toFixed(3)+' '+unit:'—';}
async function refresh(){const revision=controlRevision,sequence=++statusSequence;try{const r=await fetch('/api/hm-motor/status',{cache:'no-store'});const d=await r.json();if(revision!==controlRevision||sequence<appliedStatusSequence)return;if(!r.ok||!d.ok)throw Error(d.message);appliedStatusSequence=sequence;state=d.data;adoptControl(state);showJob(state);showRpmLimit(state);if(e('message').textContent==='正在读取服务状态…')message('调试服务在线；尚未使能电机');const s=state,f=s.feedback;const fresh=motorFresh(s);renderMotorHealth(s);e('connect').disabled=s.enable_requested||s.active||autoPreparing;e('connect').textContent=s.connected?'重新连接 can2（最多3次）':'连接 can2（最多3次）';e('query').disabled=!s.connected;e('read').disabled=!s.connected||!fresh||s.enable_requested||s.parameters_reading;e('enable').disabled=!s.connected||s.enable_requested||s.parameters_reading||!s.mapping_ready||!fresh||!!f?.error;e('start').disabled=!s.enable_requested||!fresh||s.active||!s.mapping_ready||!!f?.error;e('current').disabled=!fresh||!Number.isFinite(f?.position_rad);e('motorId').disabled=e('masterId').disabled=s.connected;e('parameters').textContent=JSON.stringify(s.registers,null,2);e('readiness').textContent=`CAN监听：${s.connected?'已打开':'未打开'} · 电机：${fresh?'反馈正常':'无新鲜反馈'} · 参数：${s.mapping_ready?'已核对':'未齐全'} · 使能：${s.enable_requested?'请求已发送（需核对现场）':'未请求'} · 动作：${s.active?s.mode:'空闲'} · 反馈：${fresh?'新鲜':s.feedback_age_s===null?'无，请核对电机供电、PCAN 通道 B 接线及 ID':s.feedback_age_s+' 秒前'}`;e('feedback').replaceChildren();const data=[['位置',value(f?.position_rad,'rad')],['速度',value(f?.velocity_rad_s,'rad/s')],['扭矩',value(f?.torque_nm,'Nm')],['MOS 温度',value(f?.mos_temperature_c,'°C')],['转子温度',value(f?.rotor_temperature_c,'°C')],['电机状态',!fresh?'反馈过期':f?.state==='enabled'?'已使能':f?.state==='standby'?'待机':'异常'],['原始状态码',f?.raw_status_code??'—'],['故障码',f?.error??'—']];for(const [label,v] of data){const el=document.createElement('div');el.textContent=label+'：'+v;e('feedback').append(el);}e('log').textContent=s.events.slice(-35).map(x=>new Date(x.time*1000).toLocaleTimeString()+' '+x.message).join('\n');}catch(err){if(revision!==controlRevision||sequence<appliedStatusSequence)return;state=null;e('enable').disabled=e('start').disabled=e('runJob').disabled=true;message('电机状态暂时不可用：'+err.message);}}
async function link(){try{const r=await fetch('/api/hm-motor/link'),d=await r.json(),s=d.data;const st=s.can_state||'';const note=st==='ERROR-ACTIVE'?'ERROR-ACTIVE（正常）':st==='ERROR-PASSIVE'?'ERROR-PASSIVE（降级）':st==='BUS-OFF'?'BUS-OFF（需恢复）':(st||s.message||'');e('link').textContent=`can2：${s.up?'UP':'DOWN'} · ${s.bitrate??'未配置'} bit/s · ${note}`;}catch(err){e('link').textContent='CAN 状态不可用';}}
setInterval(heartbeat,300);
function leave(){const owned=heartbeatWanted;heartbeatWanted=false;controlRevision++;if(owned)fetch('/api/hm-motor/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'stop',client}),keepalive:true}).catch(()=>{});}
document.addEventListener('visibilitychange',()=>{if(document.hidden)leave();});window.addEventListener('pagehide',leave);
async function statusLoop(){try{await refresh();if(state)await prepareConnection(state);}finally{setTimeout(statusLoop,state?.enable_requested?400:1000);}}
async function linkLoop(){try{await link();}finally{setTimeout(linkLoop,5000);}}
async function pairLoop(){try{await refreshHandlePair();}finally{setTimeout(pairLoop,pairedJobRunning?750:1500);}}
jobFields();statusLoop();linkLoop();pairLoop();
</script></body></html>'''
