"use strict";
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const actions = {STOP:'停止移动'};
const kinds = {audit:'操作审计',system:'系统',command:'动作',program:'编排',error:'异常',config:'配置'};
const statuses = {paused:'已暂停',running:'模拟运行中',completed:'模拟计时结束',cancelled:'已取消',failed:'已中止',interrupted:'服务重启中断'};
const ids = [1,2,3,4,5].map(i => `bumi-0${i}`);
const clone = x => JSON.parse(JSON.stringify(x));
const timeText = (at, full=false) => new Date(at).toLocaleString('zh-CN', {timeZone:'Asia/Shanghai', ...(full?{}:{hour:'2-digit',minute:'2-digit',second:'2-digit'}),hour12:false});
const ready = r => r.online && !r.estop && r.space_ok && !r.owner && r.mode==='待机' && !r.alarm && r.battery>=20;
const reasons = r => r.estop?'急停锁定':!r.space_ok?'空间不足':!r.online?'设备离线':r.alarm|| (r.battery<20?'模拟低电量':r.owner?(r.owner_label||'已占用'):r.mode!=='待机'?'正在执行':'就绪');
let accountName, lastRequest, accountRole, state, token, connected=false, pending=false, selected=new Set(), steps=[], editingId=null, editingRevision=null;
let dirty=false, currentPage='overview', toastTimer, refreshPending=false, robotSignature='', programSignature='', logPage=1, logData, logRequest=0, detailId=null;
let draftKey;


function toast(message,error=false) {
  clearTimeout(toastTimer); $('#toast').textContent=message; $('#toast').className=error?'error':''; $('#toast').hidden=false;
  toastTimer=setTimeout(()=>$('#toast').hidden=true,5500);
}
function modal(title,body,buttons=[]) {
  detailId=null; $('#modal-title').textContent=title; $('#modal-body').innerHTML=body; $('#modal-actions').replaceChildren();
  buttons.forEach(({label,fn,primary=false,disabled=false})=>{
    const b=document.createElement('button'); b.textContent=label; b.className=primary?'primary':'secondary'; b.disabled=disabled;
    b.onclick=()=>fn(); $('#modal-actions').append(b);
  });
  if(!$('#modal').open) $('#modal').showModal();
}
function closeModal(){ $('#modal').close(); detailId=null; }
$('#modal-close').onclick=closeModal;
$('#modal').addEventListener('close',()=>detailId=null);
function discardThen(fn) {
  if(!dirty) return fn();
  modal('切换编排？','<p>当前草稿尚未保存到编排库。切换将替换这份草稿。</p>',[
    {label:'继续编辑',fn:closeModal},{label:'放弃草稿并切换',fn:()=>{closeModal();fn();},primary:true}
  ]);
}
async function api(path,body) {
  const requestId=crypto.randomUUID();
  if(['/api/control','/api/queue','/api/dequeue','/api/inventory','/api/command','/api/run','/api/stop-all','/api/cancel','/api/programs','/api/programs/archive','/api/robots'].includes(path)){
    lastRequest=requestId;
    try{localStorage.setItem('hrs-last-request:'+accountName,requestId);}catch{}
    updateControls();
  }
  const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Fleet-Token':token,'X-Request-ID':requestId},body:JSON.stringify(body),signal:AbortSignal.timeout(5000)});
  const data=await response.json();
  if(response.status===401){location.href='/login';throw new Error('请重新登录');}
  if(response.status===403) token=null;
  if(!response.ok) throw new Error(data.error||'操作失败');
  return data;
}
async function perform(fn,{urgent=false}={}) {
  if(pending&&!urgent) return;
  pending=true;updateControls();
  try{await fn();await refresh();}catch(e){toast(e.name==='TimeoutError'?'请求超时，结果尚未确认。请点击顶部“操作回执”核对，勿重复下发。':e.message,true);}
  finally{pending=false;updateControls();}
}
function page(name) {
  stopPreview();currentPage=name; $$('.page').forEach(el=>el.hidden=el.id!==name);
  $$('.nav').forEach(el=>el.classList.toggle('active',el.dataset.page===name));
  if(name==='settings'&&state)renderSettings();
  if(name==='logs')loadLogs();
  if(name==='maintenance')loadSystem();
  if(name==='network'&&state)drawNetwork();
  renderWorkspace(true);window.scrollTo({top:0});
}
$$('[data-page]').forEach(b=>b.onclick=()=>page(b.dataset.page));
$$('[data-goto]').forEach(b=>b.onclick=()=>page(b.dataset.goto));

let cardsMode=false, visibleDevices=[];
function observedAlarm(r){
  return connected && r.link.dds && r.link.faults?.length>0;
}
function observation(r){
  if(!connected)return '数据已过期';
  const l=r.link;
  if(!l.dds)return esc(l.state);
  return `SOC ${metric(l.battery)} · ${esc(l.mode_label)} (${metric(l.mode)}) · 电池温度原值 ${metric(l.battery_temp)} · SOH ${metric(l.battery_soh)} · 电机 ${metric(l.motor_count)} 个 · 最高温度原值 ${metric(l.peak_temperature)}<br><span class="${observedAlarm(r)?'result-error':''}">${esc([...(l.faults||[]),...(l.error_details||[])].join('、')||'未收到非零告警码')}</span>`;
}
function renderRobots() {
  if(!state)return;
  const query=$('#robot-search').value.trim().toLowerCase(), filter=$('#robot-filter').value;
  const group=$('#device-group'), groups=[...new Set(state.robots.map(r=>r.group).filter(Boolean))];
  if(group.dataset.key!==JSON.stringify(groups)){
    const old=group.value;
    group.replaceChildren(new Option('全部分组',''),...groups.map(g=>new Option(g,g)));
    group.value=groups.includes(old)?old:'';
    group.dataset.key=JSON.stringify(groups);
  }
  const visible=visibleDevices=state.robots.filter(r=>(!group.value||r.group===group.value)&&(r.name+' '+r.id+' '+r.code+' '+r.ip).toLowerCase().includes(query)&&(filter==='all'||filter==='ready'&&ready(r)||filter==='busy'&&r.online&&(r.owner||r.mode!=='待机')||filter==='attention'&&(!r.online||r.estop||!r.space_ok||r.alarm||r.battery<20||observedAlarm(r))));
  $('#robots').innerHTML=visible.map(r=>`<tr class="robot-row ${selected.has(r.id)?'selected':''}" data-robot="${r.id}"><td><label><input type="checkbox" aria-label="选择 ${esc(r.name)}" ${selected.has(r.id)?'checked':''}></label></td><td><strong class="device-name">${esc(r.name)}</strong><small class="device-id">${observedAlarm(r)?'<span class="result-error">DDS 告警 · </span>':''}${esc(r.code)} · ${esc(r.group||"未分组")}</small></td><td><span class="status-tag ${connected&&r.online?'online':'offline'}">${!connected?'状态过期':esc(r.connection)}</span></td><td><span class="${r.estop||!r.space_ok||r.alarm||r.battery<20?'result-error':''}">${connected?esc(r.estop?'急停锁定':!r.space_ok?'空间不足':r.alarm||(r.battery<20?'低电量':r.mode)):'—'}</span></td><td><div class="battery-cell"><progress aria-label="模拟电量" value="${r.online&&connected?r.battery:0}" max="100"></progress><span>${r.online&&connected?r.battery+'%':'—'}</span></div></td><td><span class="owner-text" title="${connected?esc(r.owner_label||'未占用'):'状态过期'}">${connected?esc(r.owner_label||'未占用'):'—'}</span></td><td><button class="text-button" data-detail="${r.id}" aria-label="查看 ${esc(r.name)} 详情">详情</button></td></tr>`).join('')||'<tr><td colspan="7" class="empty">没有符合条件的设备，请调整筛选条件。</td></tr>';
  $('.fleet-table-wrap').hidden=cardsMode;
  $('#device-cards').hidden=!cardsMode;
  if(cardsMode) $('#device-cards').innerHTML=visible.map(r=>`<article data-robot="${r.id}" class="monitor ${selected.has(r.id)?'chosen':''} ${!r.online||r.estop||!r.space_ok||r.alarm||r.battery<20||observedAlarm(r)?'warn':''}">
    <label><input type="checkbox" ${selected.has(r.id)?'checked':''}>${esc(r.name)} · ${esc(r.code)}</label>
    <div>模拟 · ${connected?esc(r.connection):'状态过期'} · ${esc(r.group||'未分组')} · ${r.online&&connected?r.battery+'% '+(r.charging?'充电中':'未充电'):'—'}</div>
    <div>${connected?esc(r.mode)+' / '+esc(r.task)+(r.progress===null?'':' '+r.progress+'%'):'状态过期'}</div>
    <div class="result-error">${esc(r.estop?'急停锁定':!r.space_ok?'空间不足':r.alarm||(r.battery<20?'低电量':''))} ${esc(r.error_code)}</div>
    <div class="observer-summary">DDS 只读 · ${observation(r)}</div><div>模拟心跳 ${connected?timeText(r.last_seen):"—"} · DDS ${connected&&r.link.dds?"有数据":"未确认"}<br>只读链路 ${connected?esc(r.link.state):"过期"} · ${metric(r.link.latency,"ms")} · ${metric(r.link.signal,"dBm")} · ICMP 丢包 ${metric(r.link.icmp_loss,"%")}</div><button class="text-button" data-detail="${r.id}">详情</button></article>`).join('')||'无匹配设备';
  const attention=state.robots.filter(r=>!r.online||r.estop||!r.space_ok||r.alarm||r.battery<20||observedAlarm(r)).length;
  $('#fleet-health').textContent=connected?`${visible.length} / 5 台 · ${attention?attention+' 台需关注':'暂无告警'}`:'连接已断开 · 数据过期';
  updateControls();
}
function updateControls() {
  const blocked=!connected||pending||accountRole==='viewer'||!!state?.runtime_fault;
  $('#query-last-request').disabled=!connected||!lastRequest;
  $('#selected-count').textContent=`已选择 ${selected.size} 台`;
  $$('#actions button').forEach(b=>b.disabled=blocked||!selected.size);
  $$('[data-direction]').forEach(b=>b.disabled=blocked||selected.size!==1);
  $$('#transport button,#enqueue').forEach(b=>b.disabled=blocked||!selected.size);
  $('#all-estop').disabled=!connected||accountRole==='viewer';
  $('#stop-all').disabled=!connected||accountRole==='viewer';
  $('#cancel-run').disabled=!connected||accountRole==='viewer'||!['running','paused'].includes(state?.run?.status);
  $('#save-program').disabled=blocked||!steps.length;
  $$('#program-list [data-run], #program-list [data-archive]').forEach(b=>b.disabled=blocked||(b.dataset.run&&['running','paused'].includes(state?.run?.status)));
  $$('#settings-list button[type=submit]').forEach(b=>b.disabled=blocked||accountRole!=='admin');
  ['save-site','download-backup','preview-restore','download-diagnostics'].forEach(id=>$('#'+id).disabled=!connected||pending||accountRole!=='admin');
  if(state)$('#selection-summary').innerHTML=[...selected].map(id=>{const r=state.robots.find(r=>r.id===id);return `<span class="selection-chip">${esc(r.name)} <small>${connected?esc(reasons(r)):'状态过期'}</small></span>`;}).join('')||'<span class="muted">在设备列表中勾选目标。</span>';
}
$('#robots').onclick=e=>{
  const d=e.target.closest('[data-detail]');if(d){showDevice(d.dataset.detail);return;}
  const card=e.target.closest('[data-robot]');if(!card)return;
  if(e.target.closest('label')&&e.target.tagName!=='INPUT')return;
  const id=card.dataset.robot;selected.has(id)?selected.delete(id):selected.add(id);renderRobots();
};
$('#device-cards').onclick=$('#robots').onclick;
$('#device-group').onchange=renderRobots;
$('#pick-group').onclick=()=>{selected=new Set(visibleDevices.map(r=>r.id));renderRobots();};
$('#toggle-cards').onclick=()=>{cardsMode=!cardsMode;$('#toggle-cards').textContent=cardsMode?'表格视图':'卡片视图';renderRobots();};
$('#select-all').onclick=()=>{selected=new Set(ids);renderRobots();};
$('#select-ready').onclick=()=>{selected=new Set(connected?state.robots.filter(ready).map(r=>r.id):[]);renderRobots();};
$('#select-none').onclick=()=>{selected.clear();renderRobots();};
$('#robot-search').oninput=renderRobots;$('#robot-filter').onchange=renderRobots;
function deviceBody(id) {
  const r=state.robots.find(r=>r.id===id);
  return `<div class="detail-hero"><div><span class="pill amber">模拟设备</span><h3>${esc(r.name)}</h3><p>${r.id}</p></div></div><dl class="detail-grid"><div><dt>登记编号 / 分组</dt><dd>${esc(r.code)} / ${esc(r.group||'未分组')}</dd></div><div><dt>固件 / SDK（登记值）</dt><dd>${esc(r.firmware||'未登记')} / ${esc(r.sdk||'未登记')}</dd></div><div><dt>模拟心跳</dt><dd>${timeText(r.last_seen,true)}</dd></div><div><dt>错误码</dt><dd>${esc(r.error_code||'无')}</dd></div><div><dt>当前状态</dt><dd>${connected?esc(r.mode):'状态过期'}</dd></div><div><dt>模拟电量</dt><dd>${connected&&r.online?r.battery+'%':'—'}</dd></div><div><dt>预留地址</dt><dd>${esc(r.ip||'尚未配置')}</dd></div><div><dt>控制占用</dt><dd>${esc(r.owner_label||'未占用')}</dd></div><div><dt>模拟告警</dt><dd>${esc(r.alarm||'无')}</dd></div><div><dt>数据时间</dt><dd>${timeText(state.server_time)}</dd></div></dl><h3>只读设备采样</h3><p class="muted">${observation(r)}</p><p class="muted">上方控制状态来自模拟器。只读采样不会触发动作。</p><h3>最近设备记录</h3>${state.logs.filter(l=>l.message.includes(id)).slice(0,5).map(l=>`<div class="activity-item"><time>${timeText(l.at)}</time><p>${esc(l.message)}</p></div>`).join('')||'<p class="muted">暂无设备记录</p>'}`;
}
function showDevice(id){modal('设备详情',deviceBody(id),[{label:'关闭',fn:closeModal}]);detailId=id;}
async function send(action,direction,targets=[...selected]) {
  const result=await api('/api/command',{targets,action,duration:direction?0.5:Number($('#duration').value),index:Number($('#teach-index').value),direction:direction||'forward'});
  const success=result.results.filter(r=>r.ok).length;
  $('#results').innerHTML=`<div class="receipt-heading">最近一次下发 · ${timeText(result.at)} · ${esc(actions[action]||'移动')}</div><strong>${success} 台模拟已下发 / ${result.results.length-success} 台失败</strong>`+result.results.map(r=>`<div class="${r.ok?'':'result-error'}">${r.ok?'✓':'!'} ${esc(r.id)} · ${esc(r.message)}</div>`).join('');
}
const operationNames={start:'启动',pause:'暂停',resume:'继续',stop:'停止',reset:'复位',estop:'模拟急停'};
function confirmTargets(title,targets,execute,extra=''){
  const names=targets.map(id=>state.robots.find(r=>r.id===id)).map(r=>esc(r.name)+' ('+esc(r.code)+')');
  modal(title,`<p>${names.join('、')}</p>${extra}`,[{label:'取消',fn:closeModal},{label:'确认执行',primary:true,fn:()=>{closeModal();execute();}}]);
}
function transport(op,targets){
  if(!connected||accountRole==='viewer'||!targets.length)return;
  const submit=()=>perform(async()=>{
    const result=await api('/api/control',{op,targets,confirmed:true});
    $('#results').innerHTML=result.results.map(r=>`<div class="${r.ok?'':'result-error'}">${r.id} · ${esc(r.message)}</div>`).join('');
    toast(operationNames[op]+' · 已处理 '+result.results.filter(r=>r.ok).length+' / '+result.results.length);
  },{urgent:op==='estop'||op==='stop'});
  if(['start','resume','reset'].includes(op))confirmTargets(operationNames[op],targets,submit,'<p>关联编排按整段处理。复位仅解除模拟锁定。</p>');
  else submit();
}
$('#transport').onclick=e=>{if(e.target.dataset.op)transport(e.target.dataset.op,[...selected]);};
$('#all-estop').onclick=()=>transport('estop',ids);
document.addEventListener('keydown',e=>{
  if(e.ctrlKey&&e.shiftKey&&e.code==='KeyS'&&!e.repeat){
    e.preventDefault();if($('#modal').open)closeModal();transport('estop',ids);
  }
});
$('#actions').onclick=e=>{
  const b=e.target.closest('[data-action]');if(!b)return;
  const action=b.dataset.action, targets=[...selected];
  const submit=()=>perform(()=>send(action,null,targets));
  if(action==='STOP')submit();
  else {confirmTargets('模拟动作预览 · '+actions[action],targets,submit,`<canvas id="single-pose" aria-label="动作姿态示意"></canvas><p>姿态示意 · 时长 ${Number($('#duration').value)} 秒，按设备分别校验。</p>`);previewPose(action);}
};

$('#enqueue').onclick=()=>{
  const due=$('#due').value, targets=[...selected], action=$('#queued-action').value;
  const payload={targets,action,index:Number($('#teach-index').value),duration:Number($('#duration').value)};
  confirmTargets('排队 · '+actions[action],targets,()=>perform(async()=>{
    await api('/api/queue',{...payload,due:due?new Date(due).getTime()/1000:Date.now()/1000});toast('已加入模拟队列');
  }),`<p>${esc(due||'立即排队')} · ${payload.duration} 秒</p>`);
};
let queueKey='';
function drawQueue(){
  const key=JSON.stringify([state.queue,connected,accountRole]);if(key===queueKey)return;queueKey=key;
  const rows=state.queue.map(j=>`<p>${esc(j.step.name||actions[j.step.action])} · ${j.targets.map(id=>id.slice(-2)).join('、')}号 · ${esc(j.actor)} · ${timeText(j.due*1000,true)} 北京时间 <button class="text-button" data-dequeue="${j.id}" ${!connected||accountRole==="viewer"?"disabled":""}>取消</button></p>`).join('');
  $('#queue-list').innerHTML=rows;
  $('#program-queue').innerHTML=rows||'<p class="muted">暂无待执行任务</p>';
}
$('#program-queue').onclick=$('#queue-list').onclick=e=>{const id=e.target.dataset.dequeue;if(id)perform(()=>api('/api/dequeue',{id}));};
$$('[data-direction]').forEach(b=>b.onclick=()=>perform(()=>send('WALK',b.dataset.direction)));
$('#stop-all').onclick=()=>perform(async()=>{await api('/api/stop-all',{});toast('全部模拟任务已停止；不是实机急停');},{urgent:true});
$('#cancel-run').onclick=()=>perform(async()=>{await api('/api/cancel',{});toast('已取消模拟编排，后续步骤不会下发');},{urgent:true});

function runHtml() {
  const r=state.run;
  if(!r)return '<div class="empty">尚无运行中的编排<br>可在动作编排中创建或启动任务。</div>';
  const active=r.status==='running';
  return `<div class="run-box"><div class="run-meta"><span>${!connected?'状态已过期':statuses[r.status]}</span><span>步骤 ${r.step} / ${r.steps.length}</span></div><strong>${esc(r.name)}</strong> · ${esc(r.actor||"未记录")}<div class="progress-caption"><span>${r.progress}% · 共 ${r.total_seconds.toFixed(1)} 秒</span><span>${active&&connected?'本步剩余 '+r.remaining_seconds.toFixed(1)+' 秒':''}</span></div><progress value="${r.progress}" max="100" aria-label="模拟计时进度"></progress><ol class="run-timeline">${r.steps.map((s,i)=>`<li class="${i+1===r.step&&active?'current':i+1<r.step||r.status==='completed'?'done':''}"><span>${i+1}. ${actions[s.action]}</span><small>${s.targets.length} 台 · ${s.duration}s</small></li>`).join('')}</ol><p>${esc(r.message)}</p></div>`;
}
function renderRun(){ $('#run-overview').innerHTML=runHtml();$('#run-programs').innerHTML=runHtml(); }
function renderPrograms() {
  const archived=$('#program-filter').value==='archived';
  const list=state.programs.filter(p=>!!p.archived===archived);
  $('#program-list').innerHTML=list.map(p=>`<article class="program-item"><div class="program-description"><h3>${esc(p.name)}</h3><p>${p.steps.length} 步 · ${p.steps.reduce((n,s)=>n+s.duration,0).toFixed(1)} 秒 · v${p.revision||1}</p><div class="program-actions">${!archived?`<button class="text-button" data-edit="${p.id}">编辑</button>`:''}<button class="text-button" data-copy="${p.id}">复制</button><button class="text-button" data-export="${p.id}">导出</button><button class="text-button" data-archive="${p.id}">${archived?'恢复':'归档'}</button></div></div>${!archived?`<button class="secondary" data-run="${p.id}">检查并运行</button>`:''}</article>`).join('')||`<div class="empty">${archived?'没有已归档的编排。':'还没有可用编排，试试左侧的欢迎模板。'}</div>`;
  $('#run-history').innerHTML=state.history.length?`<div class="table-wrap"><table><thead><tr><th>启动时间</th><th>编排</th><th>状态</th><th>进度</th><th></th></tr></thead><tbody>${state.history.map(r=>`<tr><td>${timeText(r.started_at,true)}</td><td>${esc(r.name)}</td><td><span class="pill ${r.status==='failed'||r.status==='interrupted'?'amber':''}">${statuses[r.status]}</span></td><td>${r.step}/${r.steps.length}</td><td><button class="text-button" data-history="${r.id}">详情</button></td></tr>`).join('')}</tbody></table></div>`:'<div class="empty">运行一次编排后，记录会保留在这里。</div>';
  updateControls();
}
$('#program-filter').onchange=()=>state&&renderPrograms();
$('#program-list').onclick=e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.dataset.run)perform(async()=>{
    const report=await api('/api/preflight',{id:b.dataset.run}), p=report.program;
    modal('启动检查 · '+p.name,`<p class="muted">${p.steps.length} 个步骤 · ${report.total_seconds.toFixed(1)} 秒 · 仅模拟执行</p><div class="preflight-list">${report.checks.map(c=>`<div><strong>${esc(c.name)}</strong><span class="${c.ok?'check-ok':'result-error'}">${c.ok?'✓ 就绪':esc(c.reasons.join('、'))}</span></div>`).join('')}</div>${report.errors.map(x=>`<p class="result-error">${esc(x)}</p>`).join('')}<p class="muted">启动时会重新检查设备状态与编排版本。</p><label>定时启动（本机时间，未来 24 小时）<input type="datetime-local" id="program-due" step="1"></label><p class="muted">定时任务要求保持登录。修改编排或更换设备会使旧任务失效。</p><p role="alert" class="result-error" id="schedule-error"></p>`,[
      {label:'返回',fn:closeModal},{label:'定时执行',disabled:!report.ok,fn:()=>perform(async()=>{
        const due=new Date($('#program-due').value).getTime()/1000;
        if(!Number.isFinite(due)||due<=Date.now()/1000||due>Date.now()/1000+86400){
          $('#schedule-error').textContent='请选择未来 24 小时内的本机时间';return;
        }
        try{await api('/api/queue',{program_id:p.id,revision:p.revision||1,confirmed:true,due});}
        catch(err){$('#schedule-error').textContent=err.message;return;}
        closeModal();toast('整段编排已加入定时队列');
      })},{label:'立即执行',primary:true,disabled:!report.ok,fn:()=>perform(async()=>{if($('#program-due').value){$('#schedule-error').textContent='已填写定时时间，请选择定时执行或先清空时间';return;}await api('/api/run',{id:p.id,revision:p.revision||1});closeModal();toast('模拟编排已启动');})}
    ]);
  });
  const p=state.programs.find(p=>p.id===(b.dataset.edit||b.dataset.copy||b.dataset.export||b.dataset.archive));
  if(!p)return;
  if(b.dataset.edit||b.dataset.copy)discardThen(()=>loadEditor(p,!!b.dataset.copy));
  if(b.dataset.export)downloadProgram(p);
  if(b.dataset.archive)perform(async()=>{await api('/api/programs/archive',{id:p.id,archived:!p.archived});toast(p.archived?'编排已恢复':'编排已归档，可在“已归档”中恢复');});
};
$('#run-history').onclick=e=>{
  const b=e.target.closest('[data-history]');if(!b)return;
  const r=state.history.find(r=>r.id===b.dataset.history);
  modal('任务记录',`<h3>${esc(r.name)}</h3><p>发起人 · ${esc(r.actor||"未记录")}</p><p class="muted">${statuses[r.status]} · ${timeText(r.started_at,true)}</p><p>${esc(r.message)}</p><ol class="run-timeline">${r.steps.map((s,i)=>`<li><span>${i+1}. ${actions[s.action]}</span><small>${s.targets.map(x=>x.slice(-2)).join('、')}号 · ${s.duration}秒</small></li>`).join('')}</ol><p class="muted">本记录保存启动时的动作快照；后续编辑编排不影响历史。</p>`,[{label:'关闭',fn:closeModal}]);
};
function validateDraft(data) {
  if(!data||typeof data!=='object'||typeof data.name!=='string'||!data.name.trim()||data.name.length>60)throw new Error('请填写 1～60 字的编排名称');
  if(!Array.isArray(data.steps)||data.steps.length<1||data.steps.length>30)throw new Error('编排需要 1～30 个步骤');
  return {name:data.name.trim(),steps:data.steps.map((s,i)=>{
    if(!s||!Object.hasOwn(actions,s.action)||typeof s.duration!=='number'||!Number.isFinite(s.duration)||s.duration<.1||s.duration>60||!Number.isInteger(s.index??1)||(s.index??1)<1||(s.index??1)>999||!Array.isArray(s.targets)||!s.targets.length||s.targets.length>5||s.targets.some(id=>!ids.includes(id)))throw new Error(`步骤 ${i+1} 的动作、目标、时长或示教编号无效`);
    return {action:s.action,duration:s.duration,index:s.index??1,targets:[...new Set(s.targets)]};
  })};
}
function stashDraft() {
  dirty=true;
  try{localStorage.setItem(draftKey,JSON.stringify({id:editingId,revision:editingRevision,name:$('#program-name').value,steps}));$('#draft-status').textContent='未保存到编排库 · 草稿已自动保存在本浏览器';}
  catch{$('#draft-status').textContent='浏览器不允许保存草稿，请及时保存到编排库';}
  renderEditorSummary();drawPlan();
}
function renderEditorSummary(){const secs=steps.reduce((n,s)=>n+(Number.isFinite(s.duration)?s.duration:0),0);$('#editor-summary').textContent=`${steps.length} 个步骤 · ${secs.toFixed(1)} 秒 · ${new Set(steps.flatMap(s=>s.targets)).size} 台参与`;}
function loadEditor(p,copy=false) {
  editingId=copy?null:p.id||null;editingRevision=copy?null:p.revision||1;
  $('#program-name').value=(p.name+(copy?' · 副本':'')).slice(0,60);steps=clone(p.steps);
  $('#editor-title').textContent=editingId?'编辑编排':'新建编排';$('#save-program').textContent=editingId?'保存修改':'保存编排';
  renderSteps();stashDraft();if(!copy&&editingId){dirty=false;$('#draft-status').textContent=`已载入 v${editingRevision} · 修改后保存更新`;}
}
function blankEditor(){editingId=null;editingRevision=null;$('#program-name').value='';steps=[{action:'CHEER',duration:3,index:1,targets:[...ids]}];$('#editor-title').textContent='新建编排';$('#save-program').textContent='保存编排';renderSteps();stashDraft();dirty=false;}
$('#new-program').onclick=()=>discardThen(blankEditor);
$('#load-template').onclick=()=>discardThen(()=>loadEditor({name:'五机欢迎表演',steps:[{action:'CHEER',duration:3,index:1,targets:[...ids]},{action:'SWING',duration:4,index:1,targets:['bumi-01','bumi-02']},{action:'DANCE',duration:8,index:1,targets:['bumi-03','bumi-04','bumi-05']}]}));
function renderSteps() {
  $('#steps').innerHTML=steps.map((s,i)=>`<div class="step" data-step="${i}"><div class="step-head"><strong>步骤 ${i+1}</strong><div><button class="text-button" data-up="${i}" ${i===0?'disabled':''}>上移</button><button class="text-button" data-down="${i}" ${i===steps.length-1?'disabled':''}>下移</button><button class="text-button" data-clone="${i}">复制</button><button class="text-button" data-remove="${i}">移除</button></div></div><div class="step-fields"><label>动作<select data-field="action">${Object.entries(actions).map(([k,v])=>`<option value="${k}" ${s.action===k?'selected':''}>${v}</option>`).join('')}</select></label><label>时长 / 秒<input data-field="duration" type="number" min="0.1" max="60" step="0.1" value="${esc(s.duration)}"></label><label>示教编号<input data-field="index" type="number" min="1" max="999" value="${esc(s.index)}" ${s.action!=='PLAYTEACH'?'disabled':''}></label></div><div class="target-options">${ids.map(id=>`<label><input type="checkbox" data-target="${id}" ${s.targets.includes(id)?'checked':''}>${id.slice(-2)}号</label>`).join('')}</div></div>`).join('')||'<div class="empty">点击“添加步骤”开始编排。</div>';
  renderEditorSummary();drawPlan();updateControls();
}
$('#add-step').onclick=()=>{if(steps.length>=30)return toast('最多 30 个步骤',true);steps.push({action:'CHEER',duration:3,index:1,targets:[...ids]});renderSteps();stashDraft();};
$('#steps').oninput=e=>{
  const box=e.target.closest('[data-step]');if(!box)return;const s=steps[Number(box.dataset.step)];
  if(e.target.dataset.field){const f=e.target.dataset.field;s[f]=f==='action'?e.target.value:Number(e.target.value);if(f==='action')box.querySelector('[data-field="index"]').disabled=s.action!=='PLAYTEACH';}
  if(e.target.dataset.target){const id=e.target.dataset.target;s.targets=e.target.checked?[...new Set([...s.targets,id])]:s.targets.filter(x=>x!==id);}
  stashDraft();
};
$('#steps').onclick=e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.dataset.remove!==undefined)steps.splice(Number(b.dataset.remove),1);
  if(b.dataset.up!==undefined){const i=Number(b.dataset.up);[steps[i-1],steps[i]]=[steps[i],steps[i-1]];}
  if(b.dataset.down!==undefined){const i=Number(b.dataset.down);[steps[i],steps[i+1]]=[steps[i+1],steps[i]];}
  if(b.dataset.clone!==undefined){if(steps.length>=30)return toast('最多 30 个步骤',true);const i=Number(b.dataset.clone);steps.splice(i+1,0,clone(steps[i]));}
  renderSteps();stashDraft();
};
$('#program-name').oninput=stashDraft;
$('#save-program').onclick=()=>perform(async()=>{
  const draft=validateDraft({name:$('#program-name').value,steps});
  const result=await api('/api/programs',{...draft,...(editingId?{id:editingId,revision:editingRevision}:{})});
  loadEditor(result);dirty=false;toast(`已保存到编排库 · v${result.revision}`);
});
function download(data,name){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function downloadProgram(p){download({format:'bumi-fleet-program',version:1,...validateDraft(p)},'bumi-program.json');}
$('#export-draft').onclick=()=>{try{downloadProgram({name:$('#program-name').value,steps});}catch(e){toast(e.message,true);}};
$('#import-program').onclick=()=>$('#import-file').click();
$('#import-file').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  try{if(file.size>65536)throw new Error('编排文件不能超过 64 KB');const p=validateDraft(JSON.parse(await file.text()));discardThen(()=>loadEditor(p));}
  catch(e){toast('导入失败：'+e.message,true);}finally{$('#import-file').value='';}
};

function renderRecent(){ $('#recent-logs').innerHTML=state.logs.slice(0,4).map(l=>`<div class="activity-item"><time>${timeText(l.at)}</time><p>${esc(l.message)}</p></div>`).join(''); }
async function loadLogs(){
  const request=++logRequest;
  try{
    const query=new URLSearchParams({page:logPage,kind:$('#log-filter').value,q:$('#log-search').value.trim()});
    const response=await fetch('/api/logs?'+query,{signal:AbortSignal.timeout(5000)});if(!response.ok)throw new Error('记录加载失败');
    const data=await response.json();if(request!==logRequest)return;logData=data;logPage=data.page;
    $('#log-table').innerHTML=data.items.map(l=>`<tr><td>${timeText(l.at,true)}</td><td><span class="pill ${l.kind==='error'?'amber':''}">${kinds[l.kind]||esc(l.kind)}</span></td><td>${esc(l.message)}</td></tr>`).join('')||'<tr><td colspan="3">没有匹配记录，试试其他关键词。</td></tr>';
    $('#log-page-info').textContent=`共 ${data.total} 条 · 第 ${data.page} / ${data.pages} 页`;
    $('#logs-prev').disabled=data.page<=1;$('#logs-next').disabled=data.page>=data.pages;
  }catch(e){if(request===logRequest)$('#log-page-info').textContent='记录加载失败；显示内容可能已过期';}
}
let searchTimer;
$('#log-search').oninput=()=>{clearTimeout(searchTimer);logPage=1;searchTimer=setTimeout(loadLogs,250);};
$('#log-filter').onchange=()=>{logPage=1;loadLogs();};
$('#logs-prev').onclick=()=>{logPage--;loadLogs();};$('#logs-next').onclick=()=>{logPage++;loadLogs();};
$('#export-logs').onclick=()=>{if(logData)download(logData.items,'bumi-logs-page-'+logData.page+'.json');};
function fillPosition(){
  const form=$('#device-form'), r=state.robots.find(r=>r.id===form.elements.id.value);
  for(const key of ['code','name','ip','group','firmware','sdk'])form.elements[key].value=r[key]||'';
}
$('#device-form').elements.id.onchange=fillPosition;
async function checkDevices(payload){
  const {rows}=await api('/api/inventory/check',payload);
  modal('核对登记位置',rows.map(r=>`<p>${r.id} · ${esc(r.code)} · ${esc(r.name)} · ${esc(r.ip)} · ${esc(r.group)}</p>`).join('')+'<p class="muted">已有编排仍指向原位置。请核对新的设备对应关系。</p>',[
    {label:'取消',fn:closeModal},{label:'确认登记',primary:true,fn:()=>perform(async()=>{
      await api('/api/inventory',{rows});closeModal();await refresh();renderSettings();toast('已登记 '+rows.length+' 台设备');
    })}]);
}
$('#device-form').onsubmit=e=>{e.preventDefault();perform(()=>checkDevices({rows:[Object.fromEntries(new FormData(e.target))]}));};
$('#csv-template').onclick=()=>{
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\uFEFF位置,设备编号,名称,IP,分组,固件版本,SDK版本\r\nbumi-01,HRS01,展厅一号,192.0.2.1,A组,,\r\n'],{type:'text/csv'}));a.download='设备登记模板.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
$('#import-devices').onclick=()=>perform(async()=>{
  const file=$('#csv-devices').files[0];if(!file||file.size>32000)throw Error('请选择 32 KB 以内的 UTF-8 CSV 文件');
  await checkDevices({csv:await file.text()});
});
function renderSettings(){
  $('#registration').hidden=accountRole!=='admin';
  $('#device-form').elements.id.replaceChildren(...ids.map(id=>new Option(id,id)));
  fillPosition();
  $('#settings-list').innerHTML=state.robots.map(r=>`<form class="panel setting-card" data-settings="${r.id}"><div class="setting-title"><strong>${esc(r.name)}</strong><span class="pill">${r.id} · 模拟接入</span></div><div class="setting-fields"><label>设备名称<input name="name" maxlength="30" value="${esc(r.name)}" required></label><label>实机 IP / 地址（预留）<input name="ip" maxlength="100" placeholder="尚未配置" value="${esc(r.ip)}"></label><label>模拟电量 / %<input name="battery" type="number" min="0" max="100" step="1" value="${r.battery}" required></label><label>模拟故障<select name="alarm">${['','模拟电机故障','模拟温度报警','模拟跌倒','模拟堵转'].map(a=>`<option value="${a}" ${a===r.alarm?'selected':''}>${a||'无故障'}</option>`).join('')}</select></label></div><div class="setting-footer"><label class="online-toggle"><input type="checkbox" name="online" ${r.online?'checked':''}>模拟在线</label><label class="online-toggle"><input type="checkbox" name="connecting" ${r.connecting?'checked':''}>模拟连接中</label><label class="online-toggle"><input type="checkbox" name="charging" ${r.charging?'checked':''}>模拟充电</label><label class="online-toggle"><input type="checkbox" name="space_ok" ${r.space_ok?'checked':''}>模拟空间充足</label><button class="secondary" type="submit">保存设置</button></div></form>`).join('');updateControls();
}
$('#settings-list').onsubmit=e=>{e.preventDefault();const form=e.target;perform(async()=>{await api('/api/robots',{id:form.dataset.settings,name:form.elements.name.value,ip:form.elements.ip.value,online:form.elements.online.checked,charging:form.elements.charging.checked,space_ok:form.elements.space_ok.checked,connecting:form.elements.connecting.checked,battery:Number(form.elements.battery.value),alarm:form.elements.alarm.value});toast('设置已保存；低电量或故障会中止相关模拟任务');});};
async function refresh(){
  if(refreshPending)return;refreshPending=true;
  try{
    if(!token){const session=await fetch('/api/session',{signal:AbortSignal.timeout(3000)});if(session.status===401){location.href='/login';return;}if(!session.ok)throw new Error('会话不可用');const identity=await session.json();
      if(accountName&&accountName!==identity.name){location.reload();return;}
      token=identity.token;accountRole=identity.role;accountName=identity.name;try{lastRequest=localStorage.getItem('hrs-last-request:'+accountName);}catch{lastRequest=null;}}
    const response=await fetch('/api/state',{signal:AbortSignal.timeout(3000)});if(response.status===401){location.replace('/login');return;}if(!response.ok)throw new Error('连接异常');
    const next=await response.json();if(next.version!=='0.2')throw new Error('服务版本未更新');
    state=next;const wasConnected=connected;connected=true;$('#connection-banner').hidden=true;$('#connection').textContent='服务已连接';
    const online=state.robots.filter(r=>r.online);
    $('#online-count').innerHTML=online.length+'<small>/ 5 台</small>';
    $('#battery-average').innerHTML=online.length?Math.round(online.reduce((n,r)=>n+r.battery,0)/online.length)+'<small>%</small>':'—';
    $('#busy-count').innerHTML=state.robots.filter(r=>r.online&&(r.owner||r.mode!=='待机')).length+'<small>台</small>';
    const rs=JSON.stringify(state.robots.map(({last_seen,progress,link,...r})=>[r,link.dds,link.faults]));if(cardsMode||rs!==robotSignature||!wasConnected){renderRobots();robotSignature=rs;}
    const ps=JSON.stringify([state.programs,state.history,state.run?.status]);if(ps!==programSignature||!wasConnected){renderPrograms();programSignature=ps;}
    renderRun();renderRecent();drawQueue();updateControls();renderWorkspace(false);if(currentPage==='network')drawNetwork();
    if(!wasConnected){
      loadSystem();
      if(currentPage==='settings'&&!$('#settings-list').children.length)renderSettings();
      renderWorkspace(true);
    }
    if(detailId&&$('#modal').open)$('#modal-body').innerHTML=deviceBody(detailId);
    if(currentPage==='logs')loadLogs();
  }catch(e){
    connected=false;token=null;$('#connection-banner').hidden=false;$('#connection').textContent='服务断开 · 重连中';
    $('#online-count').textContent='—';$('#battery-average').textContent='—';$('#busy-count').textContent='—';
    if(state){
      for(const r of state.robots)r.link={state:'数据已过期',dds:false};
      if(currentPage==='network')drawNetwork();
      renderRobots();renderRun();drawQueue();renderWorkspace(false);if(detailId)$('#modal-body').innerHTML=deviceBody(detailId);}updateControls();robotSignature='';
  }finally{refreshPending=false;}
}

let siteDirty=false, restoreToken=null, restoreGeneration=0;
async function apiGet(path){
  const response=await fetch(path,{signal:AbortSignal.timeout(10000)});
  const data=await response.json();
  if(response.status===401){location.href='/login';throw new Error('请重新登录');}
  if(!response.ok)throw new Error(data.error||'读取失败');
  return data;
}
async function loadSystem(){
  try{
    const info=await apiGet('/api/system');
    $('#site-label').textContent=info.site.site_name;
    const mb=n=>(n/1024/1024).toFixed(1)+' MB';
    $('#system-info').innerHTML=`<dl class="system-metrics"><div><dt>产品版本</dt><dd>${esc(info.version)}</dd></div><div><dt>运行模式</dt><dd>模拟模式 · 5 台</dd></div><div><dt>服务启动时间</dt><dd>${timeText(info.started_at,true)}</dd></div><div><dt>本次运行时长</dt><dd>${Math.floor(info.uptime_seconds/60)} 分钟</dd></div><div><dt>数据库大小</dt><dd>${mb(info.database_bytes)}</dd></div><div><dt>磁盘可用空间</dt><dd>${(info.free_disk_bytes/1024/1024/1024).toFixed(1)} GB</dd></div><div><dt>编排 / 任务历史</dt><dd>${info.program_count} / ${info.history_count}</dd></div><div><dt>运行日志</dt><dd>${info.log_count} 条</dd></div><div><dt>普通日志通道</dt><dd>${info.event_channel.running?"运行中":"已停止"} · 等待 ${info.event_channel.pending} · 丢弃 ${info.event_channel.dropped} · 失败 ${info.event_channel.failed}</dd></div></dl>${info.runtime_fault?'<p class="system-status-warning">控制服务异常：'+esc(info.runtime_fault)+'。请导出诊断后重启。</p>':''}<p class="muted">${info.backup_files.length?'最近恢复前备份：'+esc(info.backup_files[info.backup_files.length-1]):'尚未进行过业务恢复。恢复前会自动保留原配置。'}</p>`;
    if(!siteDirty){for(const key of ['site_name','customer','notes'])$('#site-form').elements[key].value=info.site[key];}
  }catch(e){$('#system-info').textContent=e.message;}
}
$('#site-form').oninput=()=>siteDirty=true;
$('#site-form').onsubmit=e=>{e.preventDefault();perform(async()=>{
  const f=e.target;
  await api('/api/site',{site_name:f.elements.site_name.value,customer:f.elements.customer.value,notes:f.elements.notes.value});
  siteDirty=false;await loadSystem();toast('现场配置已保存');
});};
$('#refresh-system').onclick=loadSystem;
$('#download-backup').onclick=()=>perform(async()=>{
  const backup=await apiGet('/api/maintenance/backup');
  download(backup,'涵锐杉-业务备份-'+new Date().toISOString().slice(0,10)+'.json');
  toast('业务备份已导出，不含账号密码');
});
$('#download-diagnostics').onclick=()=>perform(async()=>{
  const report=await apiGet('/api/maintenance/diagnostics');
  download(report,'涵锐杉-脱敏诊断-'+new Date().toISOString().slice(0,10)+'.json');
  toast('脱敏诊断已导出');
});
$('#restore-file').onchange=()=>{restoreGeneration++;restoreToken=null;$('#restore-preview').textContent='';};
$('#preview-restore').onclick=()=>perform(async()=>{
  restoreToken=null;const generation=restoreGeneration, file=$('#restore-file').files[0];
  if(!file)throw new Error('请先选择业务备份 JSON 文件');
  if(file.size>8*1024*1024)throw new Error('业务备份不能超过 8 MB');
  let content;try{content=JSON.parse(await file.text());}catch{throw new Error('不是有效的 JSON 文件');}
  const report=await api('/api/maintenance/restore-preview',content);
  if(generation!==restoreGeneration)return;
  restoreToken=report.token;
  $('#restore-preview').innerHTML=`<strong>检查通过：${esc(file.name)}</strong><p>现场：${esc(report.site_name)}<br>设备 ${report.devices} 台，编排 ${report.programs} 个。<br>新增 ${report.added} 个，替换 ${report.replaced} 个，移除 ${report.removed} 个现有编排。</p><p class="result-error">${esc(report.message)}</p><button type="button" id="confirm-restore" class="danger">确认恢复这份备份</button><p class="muted">确认有效期 5 分钟。配置有变化时需重新检查。</p>`;
  $('#confirm-restore').onclick=()=>perform(async()=>{
    if(!restoreToken)throw new Error('请重新检查备份');
    const result=await api('/api/maintenance/restore',{token:restoreToken});
    restoreToken=null;siteDirty=false;programSignature='';robotSignature='';
    $('#restore-preview').textContent='恢复完成。原配置已保留为：'+result.safety_backup;
    await loadSystem();toast('业务数据已恢复；账号和历史记录保持不变');
  });
});

let library;
function metric(n,unit=''){return Number.isFinite(n)?esc(n)+unit:'—';}
function drawNetwork(){
  $('#observers').innerHTML='<table><thead><tr><th>设备</th><th>观察器 / DDS</th><th>SSH 往返 / 失败率</th><th>ICMP 延迟 / 丢包</th><th>信号</th><th>采样时间 / 序号</th><th>只读状态与错误码</th><th>管理</th></tr></thead><tbody>'+state.robots.map(r=>{
    const l=r.link, open=l.state!=='未连接';
    return `<tr><td>${esc(r.code)}<br>${esc(r.ip||'未登记')}</td><td>${esc(l.state)}<br>${l.dds?'收到状态':'未确认'}</td><td>${metric(l.latency,' ms')} / ${metric(l.loss,'%')}</td><td>${metric(l.icmp_ms,' ms')} / ${metric(l.icmp_loss,'%')}</td><td>${metric(l.signal,' dBm')}</td><td>${l.at?timeText(l.at):'—'} / ${metric(l.seq)}</td><td>${observation(r)}${r.capture_error?'<div class="result-error">存档失败，请检查磁盘</div>':r.policy.record?'<div>已启用记录</div>':''}</td><td>${accountRole==='admin'?`<button data-link="${r.id}" ${r.ip&&connected?'':'disabled'}>${open?'断开':'只读连接'}</button> <button data-frames="${r.id}" ${open&&connected?'':'disabled'}>采样</button>`:'只读'}</td></tr>`;
  }).join('')+'</tbody></table>';
  $('#catalog-list').innerHTML='<table><thead><tr><th>指令</th><th>官方含义</th><th>模拟用途</th><th>已连接 SDK 枚举中可见</th></tr></thead><tbody>'+library.commands.map(key=>`<tr><td>${esc(key)}</td><td>${esc(library.labels[key])}</td><td>${esc(actions[key]||(key==='WALK'?'单台移动':'仅列出'))}</td><td>${state.robots.filter(r=>r.link.commands?.includes(key)).map(r=>esc(r.code)).join('、')||'—'}</td></tr>`).join('')+'</tbody></table>';
}
$('#observers').onclick=e=>{
  const {link,frames}=e.target.dataset;
  if(frames)return perform(async()=>download(await apiGet('/api/frames?id='+frames),frames+'-samples.json'));
  if(!link)return;
  const r=state.robots.find(r=>r.id===link), open=r.link.state!=='未连接';
  const submit=()=>perform(()=>api('/api/observer',{id:link,ip:r.ip,code:r.code,operation:open?'disconnect':'connect',confirmed:true}));
  if(open)submit();else confirmTargets('启动只读采集',[link],submit,'<p>将在 '+esc(r.ip)+'（'+esc(r.policy.username||'SSH 配置用户')+' / '+esc(r.policy.port||'SSH 配置端口')+'）上通过 SSH 启动已安装的观察器，并定期发出 ICMP 探测，连接失败自动重试。请先确认该设备的 DDS 通道独立。</p>');
};
async function boot(){
  try{library=await apiGet('/api/catalog');}catch(e){toast('无法加载动作目录，请刷新重试',true);return;}
  Object.assign(actions,library.preview);
  $('#catalog-source').textContent='Noetix Bumi SDK · '+library.revision.slice(0,12)+' · 本地快照，共 '+library.commands.length+' 个枚举。枚举存在不代表固件可执行。';
  for(const [value,label] of Object.entries(library.preview)){
    $('#queued-action').add(new Option(label,value));
    if(!$('#actions').querySelector('[data-action="'+value+'"]')){
      const b=document.createElement('button');b.dataset.action=value;b.textContent=label;$('#actions').append(b);
    }
  }
  const identity=await apiGet('/api/session');
  accountName=identity.name;draftKey='hrs-draft:'+identity.name;
  let saved;try{saved=JSON.parse(localStorage.getItem(draftKey)||'null');}catch{}
  if(saved){try{const safe=validateDraft({...saved,name:saved.name||'未命名草稿'});loadEditor({...safe,name:saved.name,id:saved.id,revision:saved.revision});dirty=true;$('#draft-status').textContent='已恢复本浏览器的草稿，请核对后保存';}catch{blankEditor();}}
  else blankEditor();
  await refresh();setInterval(refresh,1000);setInterval(()=>$('#clock').textContent=timeText(new Date(),true),1000);
}

$('#query-last-request').onclick=()=>perform(async()=>{
  if(!lastRequest)throw new Error('当前账号尚无操作回执');
  const receipt=await apiGet('/api/requests?id='+encodeURIComponent(lastRequest));
  const labels={succeeded:'服务端已处理',rejected:'服务端已拒绝',pending:'待核对',uncertain:'执行结果待核对'};
  const routeNames={'/api/control':'状态控制','/api/queue':'排队','/api/dequeue':'取消排队','/api/inventory':'设备登记','/api/command':'手动动作','/api/run':'启动编排','/api/stop-all':'全部停止','/api/cancel':'取消编排','/api/programs':'保存编排','/api/programs/archive':'归档操作','/api/robots':'设备配置'};
  const response=receipt.response;
  modal('操作回执',`<dl class="detail-grid"><div><dt>操作类型</dt><dd>${routeNames[receipt.route]||esc(receipt.route)}</dd></div><div><dt>处理状态</dt><dd>${labels[receipt.status]}</dd></div><div><dt>提交时间</dt><dd>${timeText(receipt.created_at,true)}</dd></div><div><dt>请求编号</dt><dd>${esc(receipt.request_id)}</dd></div></dl>${response?.results?response.results.map(r=>`<p class="${r.ok?'':'result-error'}">${esc(r.id)} · ${esc(r.message)}</p>`).join(''):response?.error?'<p class="result-error">'+esc(response.error)+'</p>':''}<p class="muted">这是服务端处理回执，不是实机动作完成证明。结果待核对时请结合设备状态与运行记录判断，不要直接重复下发。</p>`,[{label:'关闭',fn:closeModal}]);
});
$('#logout').onclick=()=>perform(async()=>{await api('/api/logout',{});location.href='/login';});
window.addEventListener("DOMContentLoaded",boot);
