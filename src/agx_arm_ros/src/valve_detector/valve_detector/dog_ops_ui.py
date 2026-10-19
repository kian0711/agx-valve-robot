"""Machine dog operations page for the main AGX Web server."""
try:
    from .robot_live_ui import ROBOT_LIVE_HTML
except ImportError:
    ROBOT_LIVE_HTML = '<div class="status-panel">实时视图模块未就绪，请联系维护。</div>'

from .speed_settings_ui import SPEED_SETTINGS_HTML
from .console_theme import APP_STYLE, app_header
DOG_OPS_HTML = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>机器狗移动操作 · 涵锐杉科技</title>
<style>[hidden]{display:none!important}
  :root { color-scheme: light; font: 14px/1.45 -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif; background: #f5f5f7; color: #1d1d1f; }
  * { box-sizing: border-box; }
  body { max-width: 1240px; margin: 0 auto; padding: 24px clamp(16px, 3vw, 36px) 40px; }
  h1, h2, h3, p { margin-top: 0; }
  h1 { margin-bottom: 4px; font-size: clamp(26px, 3vw, 36px); line-height: 1.15; letter-spacing: -.035em; }
  h2 { margin: 0; font-size: 18px; line-height: 1.25; letter-spacing: -.02em; }
  p { margin-bottom: 0; color: #6e6e73; }
  .page-header { margin-bottom: 18px; }
  .eyebrow { color: #86868b; font-size: 11px; font-weight: 700; letter-spacing: .11em; text-transform: uppercase; margin-bottom: 8px; }
  .header-line { display: flex; justify-content: space-between; align-items: end; gap: 18px; }
  .header-line p { font-size: 13px; }
  .back-link { flex: none; color: #06c; text-decoration: none; font-weight: 600; white-space: nowrap; padding-bottom: 5px; }
  .back-link:hover { text-decoration: underline; }
  #message { margin-bottom: 10px; font-weight: 600; }
  #message:empty { display: none; }
  #message.error { padding: 10px 12px; border-radius: 10px; background: #fff1f0; color: #b42318; }
  #message.good { padding: 10px 12px; border-radius: 10px; background: #eaf7ed; color: #207a3e; }
  .grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; }
  section { min-width: 0; background: #fff; border: 1px solid #e5e5ea; border-radius: 18px; padding: 18px; box-shadow: 0 3px 18px rgba(18, 32, 53, .035); }
  .operations { margin-top: 14px; }
  .section-heading { display: flex; align-items: baseline; gap: 10px; margin-bottom: 14px; }
  .section-number { color: #86868b; font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .fields { display: grid; gap: 10px; }
  .fields.two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .fields.three { grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) minmax(95px, .55fr); }
  label { display: block; min-width: 0; margin: 0; color: #5f6065; font-size: 12px; font-weight: 600; }
  input, select { display: block; width: 100%; min-width: 0; height: 38px; margin-top: 5px; padding: 0 10px; border: 1px solid #d2d2d7; border-radius: 9px; background: #fff; color: #1d1d1f; font: inherit; outline: none; }
  input:focus, select:focus { border-color: #007aff; box-shadow: 0 0 0 3px rgba(0, 122, 255, .13); }
  input[type=checkbox] { display: inline-block; width: 16px; height: 16px; margin: 0 6px 0 0; vertical-align: -3px; accent-color: #007aff; }
  button { min-height: 36px; padding: 7px 12px; border: 1px solid transparent; border-radius: 9px; background: #007aff; color: #fff; cursor: pointer; font: inherit; font-weight: 600; white-space: normal; }
  button:hover:not(:disabled) { filter: brightness(.96); }
  button:focus-visible, .back-link:focus-visible { outline: 3px solid rgba(0, 122, 255, .36); outline-offset: 2px; }
  button.secondary { background: #f5f5f7; border-color: #e5e5ea; color: #1d1d1f; }
  button.danger { background: #fff1f0; border-color: #ffd4d0; color: #b42318; }
  button:disabled { opacity: .42; cursor: not-allowed; }
  .actions, .row { display: flex; align-items: end; flex-wrap: wrap; gap: 8px; }
  .actions { margin-top: 12px; }
  .row { margin-top: 12px; }
  .row > label { flex: 1 1 260px; }
  .row > label select { width: 100%; }
  .muted { color: #6e6e73; }
  .status-panel, #queueStatus, #jobSummary { margin-top: 12px; padding: 10px 12px; border-radius: 10px; background: #f5f5f7; color: #424245; font-size: 13px; }
  #chassisState { line-height: 1.6; }
  #pointChoices { margin-top: 12px; }
  #pointChoices.muted:not(:has(.point)) { padding: 13px; border: 1px dashed #d2d2d7; border-radius: 10px; text-align: center; }
  .point { margin-top: 8px; padding: 11px 12px; border: 1px solid #e5e5ea; border-radius: 11px; background: #fbfbfd; }
  .point > label { color: #1d1d1f; font-size: 13px; }
  .point .row { align-items: center; gap: 7px 14px; margin: 9px 0; }
  .point .row label { flex: 0 1 auto; color: #424245; font-size: 12px; font-weight: 500; }
  .point button { min-height: 28px; padding: 4px 9px; margin-right: 6px; font-size: 12px; }
  #editorMode { margin-top: 12px; font-size: 12px; }
  .editor-actions { margin-top: 7px; }
  .execution-actions { margin-top: 12px; }
  .safety-note { margin-top: 12px; padding: 10px 12px; border-left: 3px solid #007aff; border-radius: 0 9px 9px 0; background: #f4f8ff; font-size: 12px; line-height: 1.55; }
  .events-heading { margin: 18px 0 8px; font-size: 13px; font-weight: 700; }
  #events { max-height: 240px; overflow: auto; padding: 2px 12px; border: 1px solid #e5e5ea; border-radius: 10px; background: #fbfbfd; color: #424245; font-size: 12px; }
  #events:empty { min-height: 42px; }
  #events div { padding: 8px 0; border-bottom: 1px solid #eeeef0; }
  #events div:last-child { border-bottom: 0; }
  @media (max-width: 920px) { .grid { grid-template-columns: 1fr; } .fields.three { grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) minmax(95px, .55fr); } }
  @media (max-width: 600px) { body { padding-top: 16px; } .header-line { align-items: start; } .header-line p { max-width: 34ch; } .back-link { font-size: 12px; } section { padding: 15px; border-radius: 15px; } .fields.three { grid-template-columns: repeat(2, minmax(0, 1fr)); } .fields.three label:first-child { grid-column: 1 / -1; } .row > label { flex-basis: 100%; } }
  @media (max-width: 400px) { .fields.two { grid-template-columns: 1fr; } .header-line { display: block; } .back-link { display: inline-block; margin-top: 6px; } }
</style>
</head>
<body class="ops-page">
<!-- APP_HEADER -->
<div class="ops-shell">
<header class="page-header"><div class="eyebrow">QUADRUPED CONTROL / OPERATIONS</div><div class="header-line"><div><h1>机器狗移动操作</h1><p>实时位置、机械臂姿态与工作点任务，一屏掌握运行状态</p></div><span class="page-tag">现场操作控制台</span></div></header>
<div class="connection-strip"><div id="chassisState" class="status-panel">尚未读取状态</div><details class="connection-settings"><summary>底盘连接设置</summary>    <div class="fields two"><label>账号 <input id="username" type="text" autocomplete="username" value="navsys"></label><label>密码 <input id="password" type="password" autocomplete="current-password"></label></div>
    <div class="actions"><button id="login">登录连接</button><button id="refresh" class="secondary">刷新状态</button><button id="forgetLogin" class="secondary">忘记登录信息</button></div>
</details></div>
<!-- ROBOT_LIVE_PANEL -->
<div class="ops-workspace"><div class="grid">

  <section>
    <div class="section-heading"><span class="section-number">01</span><h2>地图与工作点</h2></div>
    <div class="fields three"><label>任务名称 <input id="profileName" type="text" value="阀门巡检"></label><label>地图 <select id="map"><option value="">登录后读取地图</option></select></label><label>最低电量 (%) <input id="minimumSoc" type="number" min="5" max="100" value="20"></label></div>
    <div class="row"><label>识别位／回位关节速度（°/s） <input id="armSpeedDeg" type="number" min="0" step="any" value="30" required></label></div>
    <div id="pointChoices" class="muted">选择地图后显示工作点</div>
    <div id="editorMode" class="muted">新建配置</div>
    <div class="actions editor-actions"><button id="saveProfile">另存为新配置</button><button id="updateProfile" class="secondary">保存配置修改</button><button id="updateJob" class="secondary">保存队列任务修改</button></div>
  </section>
</div>
<section class="operations">
  <div class="section-heading"><span class="section-number">02</span><h2>任务与执行</h2></div>
  <div id="message" role="status" aria-live="polite"></div>
  <div id="armAlarms" class="status-panel" role="status" aria-live="polite">正在读取机械臂状态</div>
  <div id="localizationAlarm" class="status-panel" role="status" aria-live="polite">正在读取定位状态</div>
  <div class="row"><label>机器狗当前实际所在点（位置与朝向都须一致） <select id="currentLocation"><option value="">先选择地图</option></select></label><button id="relocalize" class="secondary">按当前位置重新定位</button></div>
  <div class="actions"><button id="recoverArm" class="secondary">恢复机械臂并回开机位置</button><button id="stopRecovery" class="danger" disabled>停止恢复</button></div>
  <div class="row"><label>已保存配置 <select id="profiles"></select></label><button id="editProfile" class="secondary">编辑配置</button><button id="deleteProfile" class="danger">删除配置</button><button id="createJob">创建任务</button></div>
  <div class="row"><label>任务队列 <select id="jobs"></select></label><button id="loadJob" class="secondary">查看</button><button id="editJob" class="secondary">编辑任务</button><button id="deleteJob" class="danger">删除任务</button></div>
  <div class="row"><button id="moveUp" class="secondary">任务上移</button><button id="moveDown" class="secondary">任务下移</button><button id="startQueue">按队列顺序连续执行</button><button id="stopQueue" class="danger">停止连续队列</button></div>
  <div id="queueStatus">连续队列未启动。待开始任务按上方显示顺序执行。</div>
  <div id="jobSummary">尚未选择任务</div>
  <div class="row execution-actions">
    <button id="startJob">确认区域安全并开始</button>
    <button id="accept" class="secondary">现场确认一次，连续执行全部动作</button>
    <button id="reject" class="danger">现场否定，停止流程</button>
    <button id="cancel" class="danger">取消任务并停止</button>
  </div>
  <p class="safety-note">站立并收到定位后，请现场核对站姿、位置、朝向、行走路径和机械臂空间，再确认连续执行。异常反馈会停止流程；前往下一点前机械臂须处于开机行走姿态。任务完成后仍需核对实物动作。</p>
  <div class="events-heading">执行记录</div>
  <div id="events" aria-live="polite"></div>
</section>
</div>
<footer class="ops-footer"><span>涵锐杉科技 · 多功能四足机器人控制系统</span><span>地图定位 · 工作点任务 · 实时状态</span></footer>
</div>
<script>
const $ = id => document.getElementById(id);
let selectedJob = null;
let editingProfile = null;
let editingJob = null;
let shownQueueIndex = -1;
const gates = new Set(['confirm_stand','confirm_localization','confirm_arrival','confirm_arm','confirm_point','confirm_retract','confirm_travel']);
const queueActive = new Set(['pre_retract','waiting_confirmation','running']);
const labels = {valve_running:"自动阀门作业",ready:'待开始',standing:'等待站立反馈',confirm_stand:'确认实际站稳',localizing:'等待定位',waiting_localization:'点位动作完成，等待定位恢复',confirm_localization:'核对位置与朝向',navigating:'前往工作点',confirm_arrival:'核对实际到位',confirm_arm:'确认机械臂空间安全',arm_running:'机械臂执行中',confirm_point:'确认本点任务完成',confirm_retract:'确认机械臂回收路径安全',arm_retracting:'机械臂回开机位置',confirm_travel:'确认机械臂已收纳，可前往下一点',done:'全部完成',failed:'失败',cancelled:'已取消'};
async function api(path, data) {
  const options = data === undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)};
  const response = await fetch('/api/dog-ops/'+path, options);
  const body = await response.json();
  if (!response.ok || body.ok === false) throw new Error(body.error || '请求失败');
  return body.data;
}
function message(value, bad=false) { $('message').textContent=value; $('message').className=bad?'error':'good'; }
async function run(fn) { try { await fn(); } catch(error) { message(error.message,true); } }
function renderState(s) {
  const estop=s.estop||{}, nav=s.nav_serial||{};
  $('chassisState').textContent=`连接：${s.connected?'在线':'离线'} · 电量：${s.battery_percent??'未知'}% · 急停：${estop.active?'已触发':estop.available?'未触发':'不可用'} · 地图：${s.map_id??'无'} · 导航：${s.running?'运行':'停止'} · 路点：${nav.target_id??'无'}`;
}
async function refreshState() { renderState(await api('state')); }
async function refreshRecovery() {
  const chassis=await api('state');renderState(chassis);
  $('localizationAlarm').textContent=!chassis.connected?'请先连接底盘':!chassis.running?'地图定位未启动':chassis.localization?.valid?'SLAM 实时定位反馈有效':`定位报警：${chassis.localization?.reason||'正在检查实时定位'}`;
  const s=await api('recovery');
  $('armAlarms').textContent=`机械臂：${s.travel_ready?'已收纳':'未收纳'} · ${s.execution_ready?'执行就绪':'执行未就绪'}${s.alarms?.length?' · 报警：'+s.alarms.join('；'):''}${s.phase!=='idle'?' · '+s.message:''}`;
  if(s.boot_home&&s.boot_home.phase!=='disabled')$('armAlarms').textContent+=` · 开机核验：${s.boot_home.message}`;
  if(s.boot_home?.voice?.interface_accepted===false)$('armAlarms').textContent+=` \u00b7 \u8bed\u97f3\u63d0\u793a\uff1a${s.boot_home.voice.message}`;
  $('recoverArm').disabled=Boolean(s.active);
  $('stopRecovery').disabled=!s.active;
}
$('recoverArm').onclick=()=>run(async()=>{
  if(!confirm('恢复将让机械臂按填写的关节速度回到已记录的开机位置。请确认底盘已停止、回位空间无人无障碍、急停可用。恢复后不会自动继续导航。'))return;
  await api('recovery/start',{site_safe:true,speed_deg_s:Number($('armSpeedDeg').value)});await refreshRecovery();
});
$('stopRecovery').onclick=()=>run(async()=>{await api('recovery/stop',{});await refreshRecovery();});
$('relocalize').onclick=()=>run(async()=>{
  const mapId=Number($('map').value), pointId=Number($('currentLocation').value);
  if(!mapId||!pointId)throw new Error('请选择地图和机器狗当前实际所在点');
  if(!confirm('确认机器狗已停止，实际位置和朝向均与所选参考点一致、急停可用？此操作重启定位，不会让机器狗走回该点，也不会执行任务。'))return;
  await api('localization/reseed',{map_id:mapId,waypoint_id:pointId,pose_confirmed:true});
  message('正在按当前位置重新定位；实时反馈有效后请核对地图位置与朝向，再开始任务');
  await refreshRecovery();
});
async function refreshMaps() {
  const maps=await api('maps');
  $('map').replaceChildren(new Option('选择地图',''),...maps.map(m=>new Option(`${m.name} (ID ${m.id})`,m.id)));
}
async function loadPoints() {
  const id=Number($('map').value);
  if (!id) return;
  const map=await api('maps/'+id);
  $('currentLocation').replaceChildren(new Option('选择当前实际所在点',''),...(map.waypoints||[]).filter(p=>p.is_active!==false).map(p=>new Option(`${p.name||'工作点'} (ID ${p.id})`,p.id)));
  const box=$('pointChoices'); box.replaceChildren();
  for (const p of map.waypoints||[]) {
    if (p.is_active===false) continue;
    const div=document.createElement('div'); div.className='point'; div.dataset.id=p.id;
    const title=document.createElement('label');
    const use=document.createElement('input'); use.type='checkbox'; use.className='use-point';
    title.append(use,` ${p.name||'工作点'} (ID ${p.id})`); div.append(title);
    const row=document.createElement('div'); row.className='row';
    for (const [key,text] of [['camera','启动相机'],['detector','阀门识别'],['arm','机械臂至阀门识别位置'],['retract','本点任务后机械臂回开机位置'],['before-next','下一点前回开机位置（末点也回收）'],['valve-auto','识别位后自动开阀门作业']]) {
      const label=document.createElement('label'), cb=document.createElement('input');
      cb.type='checkbox'; cb.className=key; label.append(cb,' '+text); row.append(label);
    }
    div.append(row);
    const settings=document.createElement('div');settings.className='row';
    for(const [key,text,value,min,max] of [['valve-rpm','电机转速 rpm（最大74.6）',2,.1,74.6],['valve-torque','停止扭矩 Nm（必填）','',.001,54],['valve-time','最长旋转秒数',120,.1,600],['valve-turns','最大圈数',5,.001,1000],['valve-speed','末端速度 mm/s',5,0,null]]){
      const label=document.createElement('label'),input=document.createElement('input');input.type='number';input.className=key;input.value=value;input.min=min;if(max!==null)input.max=max;input.step='any';label.append(text,input);settings.append(label);
    }
    const direction=document.createElement('select');direction.className='valve-direction';direction.append(new Option('正转','positive'),new Option('反转','negative'));settings.append(direction);
    const note=document.createElement('p');note.className='hint';note.textContent='到识别位 → 启动识别 → 稳定取值并应用已有手眼标定/补偿 → 末端保持姿态移动到基座坐标 → 电机达到扭矩停止 → 基座 Z+ 抬升200mm。超时、无转动或最大圈数停止均中止后续动作。';
    const toggle=()=>{const enabled=div.querySelector('.valve-auto').checked;settings.hidden=note.hidden=!enabled;if(enabled){div.querySelector('.arm').checked=true;div.querySelector('.camera').checked=true;} };div.querySelector('.valve-auto').onchange=toggle;toggle();
    div.append(settings,note);
    const up=document.createElement('button'); up.textContent='上移'; up.className='secondary'; up.onclick=()=>{if(div.previousElementSibling) box.insertBefore(div,div.previousElementSibling);};
    const down=document.createElement('button'); down.textContent='下移'; down.className='secondary'; down.onclick=()=>{if(div.nextElementSibling) box.insertBefore(div.nextElementSibling,div);};
    div.append(up,down); box.append(div);
  }
}
async function refreshProfiles() {
  const profiles=await api('profiles');
  const selected=$('profiles').value;
  $('profiles').replaceChildren(...profiles.map(p=>new Option(`${p.name} · ${p.points.length} 点`,p.id)));
  if (profiles.some(p=>p.id===selected)) $('profiles').value=selected;
}
async function refreshJobs() {
  const jobs=await api('jobs');
  $('jobs').replaceChildren(...jobs.map(j=>new Option(`${j.profile.name} · ${labels[j.phase]||j.phase}`,j.id)));
  if (selectedJob) $('jobs').value=selectedJob;
}
async function refreshQueue() {
  const q=await api('queue');
  const names={idle:'未启动',pre_retract:'启动前机械臂回开机位置',waiting_confirmation:'等待首任务定位现场确认',running:'正在连续执行',done:'全部完成',failed:'已停止',cancelled:'已取消'};
  const current=q.job_ids?.[q.index??0];
  if(queueActive.has(q.state) && current && shownQueueIndex!==q.index){shownQueueIndex=q.index;renderJob(await api('jobs/'+current));$('jobs').value=current;}
  if(!queueActive.has(q.state)) shownQueueIndex=-1;
  $('queueStatus').textContent=`连续队列：${names[q.state]||q.state} · ${q.job_ids?.length||0} 项${current?' · 当前任务 '+((q.index||0)+1):''}${q.error?' · '+q.error:''}`;
  $('startQueue').disabled=queueActive.has(q.state);
  $('stopQueue').disabled=!queueActive.has(q.state);
  $('moveUp').disabled=$('moveDown').disabled=queueActive.has(q.state)||!$('jobs').value;
  if(queueActive.has(q.state)) $('startJob').disabled=true;
}
function renderJob(job) {
  selectedJob=job.id;
  const point=job.profile.points[job.point_index];
  $('jobSummary').innerHTML='';
  $('jobSummary').textContent=`阶段：${labels[job.phase]||job.phase} · 第 ${Math.min(job.point_index+1,job.profile.points.length)}/${job.profile.points.length} 点 · 工作点 ID ${point?.waypoint_id??'-'}${job.error?' · '+job.error:''}`;
  $('startJob').disabled=job.phase!=='ready';
  $('accept').disabled=!gates.has(job.phase) || (job.auto_mode && job.phase!=='confirm_localization');
  $('reject').disabled=!gates.has(job.phase);
  $('accept').textContent=job.auto_mode?'现场确认一次，连续执行全部动作':'现场确认，通过并继续';
  $('cancel').disabled=['done','cancelled'].includes(job.phase);
  $('editJob').disabled=job.phase!=='ready';
  $('deleteJob').disabled=!['ready','done','failed','cancelled'].includes(job.phase);
  $('events').replaceChildren(...(job.events||[]).slice().reverse().map(e=>{const div=document.createElement('div');div.textContent=`${new Date(e.at*1000).toLocaleString()} · ${e.message}`;return div;}));
}
async function pollJob() { if (selectedJob) renderJob(await api('jobs/'+selectedJob+'/poll')); await refreshJobs(); await refreshQueue(); }
function formProfile() {
  const points=[...$('pointChoices').querySelectorAll('.point')].filter(div=>div.querySelector('.use-point').checked).map(div=>({
    waypoint_id:Number(div.dataset.id),
    camera:{start:div.querySelector('.camera').checked,valve_detection:div.querySelector('.detector').checked},
    arm:{action:div.querySelector('.arm').checked?'saved_pose':'none',
      pose_name:div.querySelector('.arm').checked?'阀门识别位置':'',
      return_initial_after:div.querySelector('.retract').checked,
      return_before_next:div.querySelector('.before-next').checked},
    valve:div.querySelector('.valve-auto').checked?{enabled:true,rpm:Number(div.querySelector('.valve-rpm').value),direction:div.querySelector('.valve-direction').value,torque_stop_nm:Number(div.querySelector('.valve-torque').value),duration_s:Number(div.querySelector('.valve-time').value),turns:Number(div.querySelector('.valve-turns').value),speed_mm_s:Number(div.querySelector('.valve-speed').value)}:{enabled:false}
  }));
  return {name:$('profileName').value,map_id:Number($('map').value),minimum_soc_percent:Number($('minimumSoc').value),arm_speed_deg_s:Number($('armSpeedDeg').value),points};
}
async function fillEditor(profile, mode, id) {
  if (!$('map').querySelector(`option[value="${profile.map_id}"]`)) await refreshMaps();
  $('profileName').value=profile.name;
  $('map').value=String(profile.map_id);
  $('minimumSoc').value=profile.minimum_soc_percent;
  $('armSpeedDeg').value=profile.arm_speed_deg_s??9;
  await loadPoints();
  const box=$('pointChoices');
  for (const point of profile.points) {
    const div=[...box.querySelectorAll('.point')].find(p=>Number(p.dataset.id)===point.waypoint_id);
    if (!div) throw new Error(`地图中找不到工作点 ${point.waypoint_id}`);
    div.querySelector('.use-point').checked=true;
    div.querySelector('.camera').checked=Boolean(point.camera?.start);
    div.querySelector('.detector').checked=Boolean(point.camera?.valve_detection);
    div.querySelector('.arm').checked=point.arm?.action==='saved_pose';
    div.querySelector('.retract').checked=Boolean(point.arm?.return_initial_after);
    div.querySelector('.before-next').checked=Boolean(point.arm?.return_before_next);
    const v=point.valve||{};div.querySelector('.valve-auto').checked=Boolean(v.enabled);div.querySelector('.valve-auto').onchange();
    for(const [cls,key] of [['valve-rpm','rpm'],['valve-torque','torque_stop_nm'],['valve-time','duration_s'],['valve-turns','turns'],['valve-speed','speed_mm_s'],['valve-direction','direction']])if(v[key]!==undefined)div.querySelector('.'+cls).value=v[key];
    box.append(div);
  }
  // Move selected points ahead in their saved execution order.
  for (const point of profile.points.slice().reverse()) {
    const div=[...box.querySelectorAll('.point')].find(p=>Number(p.dataset.id)===point.waypoint_id);
    box.prepend(div);
  }
  editingProfile=mode==='profile'?id:null;
  editingJob=mode==='job'?id:null;
  $('editorMode').textContent=mode==='profile'?'正在编辑已保存配置':mode==='job'?'正在编辑待执行任务':'新建配置';
  $('updateProfile').disabled=!editingProfile;
  $('updateJob').disabled=!editingJob;
}
const loginStorageKey='agx.chassis.login.v1';
function rememberedLogin(){try{const v=JSON.parse(localStorage.getItem(loginStorageKey)||'null');return v&&typeof v.username==='string'&&typeof v.password==='string'&&v.password?v:null;}catch{return null;}}
async function connectRemembered(){
  const saved=rememberedLogin();
  const username=$('username').value.trim();
  const password=$('password').value||(saved?.username===username?saved.password:'');
  if(!password) throw new Error('请输入底盘密码');
  $('login').disabled=true;
  try{
    await api('login',{username,password});
    let remembered=true;try{localStorage.setItem(loginStorageKey,JSON.stringify({username,password}));}catch{remembered=false;}
    $('password').value='';$('password').placeholder=remembered?'已记住，无需重复输入':'底盘密码';
    await refreshState();await refreshMaps();message(remembered?'底盘已连接，已记住此浏览器登录信息':'底盘已连接；浏览器未允许保存登录信息');
  }finally{$('login').disabled=false;}
}
$('login').onclick=()=>run(connectRemembered);
$('forgetLogin').onclick=()=>{try{localStorage.removeItem(loginStorageKey);}catch{}$('password').value='';$('password').placeholder='底盘密码';message('已清除此浏览器保存的登录信息');};
$('refresh').onclick=()=>run(refreshState);
$('map').onchange=()=>run(loadPoints);
$('profiles').onchange=()=>{editingProfile=null;$('updateProfile').disabled=true;$('editorMode').textContent='新建配置';};
$('jobs').onchange=()=>run(async()=>{editingJob=null;$('updateJob').disabled=true;renderJob(await api('jobs/'+$('jobs').value));});
$('saveProfile').onclick=()=>run(async()=>{
  const p=await api('profiles',formProfile());
  editingProfile=null;editingJob=null;$('updateProfile').disabled=true;$('updateJob').disabled=true;$('editorMode').textContent='新建配置';
  await refreshProfiles(); $('profiles').value=p.id; message('已创建新配置');
});
$('editProfile').onclick=()=>run(async()=>{
  const profile=(await api('profiles')).find(p=>p.id===$('profiles').value);
  if(!profile) throw new Error('请选择已保存配置');
  await fillEditor(profile,'profile',profile.id);message('已载入配置，可修改后点击“保存配置修改”');
});
$('updateProfile').onclick=()=>run(async()=>{
  if(!editingProfile) throw new Error('请先点击“编辑配置”');
  const p=await api('profiles/'+editingProfile+'/update',formProfile());
  await refreshProfiles();$('profiles').value=p.id;message('配置修改已保存；已创建任务不会被改动');
});
$('deleteProfile').onclick=()=>run(async()=>{
  const id=$('profiles').value;if(!id) throw new Error('请选择配置');
  if(!confirm('删除所选配置？已创建任务的独立快照仍保留。'))return;
  await api('profiles/'+id+'/delete',{});
  if(editingProfile===id){editingProfile=null;$('updateProfile').disabled=true;$('editorMode').textContent='新建配置';}
  await refreshProfiles();message('配置已删除');
});
$('createJob').onclick=()=>run(async()=>{const job=await api('jobs',{profile_id:$('profiles').value});renderJob(job);await refreshJobs();message('已创建待执行任务');});
$('loadJob').onclick=()=>run(async()=>renderJob(await api('jobs/'+$('jobs').value)));
$('editJob').onclick=()=>run(async()=>{
  const job=await api('jobs/'+$('jobs').value);
  if(job.phase!=='ready') throw new Error('只能编辑待开始任务');
  renderJob(job);await fillEditor(job.profile,'job',job.id);message('已载入队列任务，可修改后点击“保存队列任务修改”');
});
$('updateJob').onclick=()=>run(async()=>{
  if(!editingJob) throw new Error('请先点击“编辑任务”');
  const job=await api('jobs/'+editingJob+'/update',formProfile());
  renderJob(job);await refreshJobs();message('待执行任务已修改；原已保存配置未改动');
});
$('deleteJob').onclick=()=>run(async()=>{
  const id=$('jobs').value;if(!id) throw new Error('请选择任务');
  const job=await api('jobs/'+id);if(!['ready','done','failed','cancelled'].includes(job.phase)) throw new Error('运行中的任务不能删除，请先取消并确认停止');
  if(!confirm('删除所选队列任务及其执行记录？'))return;
  await api('jobs/'+id+'/delete',{});
  if(selectedJob===id){selectedJob=null;$('jobSummary').textContent='尚未选择任务';$('events').replaceChildren();$('startJob').disabled=true;$('accept').disabled=true;$('reject').disabled=true;$('cancel').disabled=true;}
  if(editingJob===id){editingJob=null;$('updateJob').disabled=true;$('editorMode').textContent='新建配置';}
  await refreshJobs();message('队列任务已删除');
});
$('moveUp').onclick=()=>run(async()=>{const id=$('jobs').value;if(!id)throw new Error('请选择待开始任务');await api('jobs/'+id+'/move',{direction:'up'});await refreshJobs();$('jobs').value=id;message('任务已上移');});
$('moveDown').onclick=()=>run(async()=>{const id=$('jobs').value;if(!id)throw new Error('请选择待开始任务');await api('jobs/'+id+'/move',{direction:'down'});await refreshJobs();$('jobs').value=id;message('任务已下移');});
$('startQueue').onclick=()=>run(async()=>{if(!confirm('确认全部待开始任务的行走路径和机械臂运动区域安全、实体急停可用？将按列表顺序连续执行同一地图任务。'))return;const q=await api('queue/start',{site_safe:true,speed_deg_s:Number($('armSpeedDeg').value)});selectedJob=q.job_ids[0];renderJob(await api('jobs/'+selectedJob));await refreshJobs();await refreshQueue();message(q.state==='pre_retract'?'正在先让机械臂回开机位置':'首任务已开始；定位后现场确认一次即可连续执行队列');});
$('stopQueue').onclick=()=>run(async()=>{if(!confirm('停止连续队列并请求停止当前底盘和机械臂动作？'))return;await api('queue/stop',{});await refreshJobs();await refreshQueue();message('已请求停止连续队列');});
$('startJob').onclick=()=>run(async()=>{if(!confirm('已确认运动区域安全、实体急停可用，开始任务准备？已有同地图有效定位时会复用定位，仍需核对站稳、位置与朝向。')) return;const job=await api('jobs/'+selectedJob+'/start',{site_safe:true,auto_mode:true});renderJob(job);message(job.reused_localization?'已复用当前定位，请现场核对站稳、位置与朝向并确认一次':'已启动站立；定位出现后请现场核对并确认一次');});
$('accept').onclick=()=>run(async()=>{const job=await api('jobs/'+selectedJob);const runAll=job.auto_mode&&job.phase==='confirm_localization';const prompt=runAll?'确认机器狗实际站稳、地图位置和朝向准确，全部工作点的行走路径与机械臂运动区域安全，开始连续执行？':`现场确认：${labels[job.phase]}？`;if(!confirm(prompt))return;renderJob(await api('jobs/'+selectedJob+'/confirm',{accepted:true,run_all:runAll}));await refreshJobs();message(runAll?'已确认，正在连续执行全部工作点':'已记录现场确认');});
$('reject').onclick=()=>run(async()=>{renderJob(await api('jobs/'+selectedJob+'/confirm',{accepted:false}));await refreshJobs();message('已停止流程');});
$('cancel').onclick=()=>run(async()=>{if(!confirm('取消任务并请求停止底盘和机械臂动作？'))return;renderJob(await api('jobs/'+selectedJob+'/cancel',{}));await refreshJobs();message('已请求取消');});
$('updateProfile').disabled=true;$('updateJob').disabled=true;$('editJob').disabled=true;$('deleteJob').disabled=true;
$('startJob').disabled=true;$('accept').disabled=true;$('reject').disabled=true;$('cancel').disabled=true;
run(async()=>{await refreshProfiles();await refreshJobs();await refreshQueue();const saved=rememberedLogin();if(saved){$('username').value=saved.username;$('password').placeholder='已记住，无需重复输入';await connectRemembered();}else{const state=await api('state');if(state.connected)await refreshMaps();}});
run(refreshRecovery);
setInterval(()=>run(async()=>{await pollJob();await refreshRecovery();}),2500);
</script>
</body>
</html>
'''


from .speed_settings_ui import SPEED_SETTINGS_HTML
_live_markup, _live_script = ROBOT_LIVE_HTML.split('<script>', 1)
DOG_OPS_HTML = DOG_OPS_HTML.replace('<!-- ROBOT_LIVE_PANEL -->', _live_markup, 1).replace('</body>', '<script>'+_live_script+'</body>', 1)
DOG_OPS_HTML = DOG_OPS_HTML.replace('</head>', APP_STYLE+'</head>', 1).replace('<!-- APP_HEADER -->', app_header('dog'), 1)

DOG_OPS_HTML += SPEED_SETTINGS_HTML
