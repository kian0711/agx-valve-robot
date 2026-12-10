'use strict';
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (v) => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const actions = {CHEER:'欢呼',SWING:'摆动',SHAKE:'摇摆',DANCE:'舞蹈',PLAYTEACH:'示教回放',STOP:'停止移动'};
const kinds = {system:'系统',command:'动作',program:'编排',error:'异常',config:'配置'};
let state, token, connected = false, selected = new Set(), steps = [], toastTimer;
const timeText = (at, full = false) => new Date(at).toLocaleString('zh-CN', {timeZone:'Asia/Shanghai', ...(full ? {} : {hour:'2-digit',minute:'2-digit',second:'2-digit'}),hour12:false});
const robotSvg = `<svg viewBox="0 0 130 140" fill="none" aria-hidden="true"><ellipse cx="65" cy="132" rx="34" ry="5" fill="#dce9e4"/><path d="M46 83 44 111 38 127 55 128 61 103 62 85M68 85 69 104 76 128 93 127 85 111 84 83" fill="#d8e2e1" stroke="#9db2af" stroke-width="1.5"/><path d="M46 85h38l5-39-19-7H58l-18 7z" fill="#f6f9f8" stroke="#9db2af" stroke-width="1.5"/><path d="m42 47-10 8-5 29 10 5 10-26M87 47l11 8 5 29-10 5-10-26" fill="#e3ece9" stroke="#9db2af" stroke-width="1.5"/><circle cx="33" cy="85" r="7" fill="#284b49"/><circle cx="97" cy="85" r="7" fill="#284b49"/><rect x="45" y="12" width="40" height="32" rx="12" fill="#f3f7f5" stroke="#9db2af" stroke-width="1.5"/><rect x="49" y="21" width="32" height="14" rx="7" fill="#254a48"/><rect x="54" y="26" width="7" height="3" rx="1.5" fill="#9ce2cb"/><rect x="69" y="26" width="7" height="3" rx="1.5" fill="#9ce2cb"/><path d="m52 55 13 7 13-7v16H52z" fill="#e0eeea"/><circle cx="65" cy="60" r="3" fill="#007d75"/><path d="M43 123h13v7H36v-4zM75 123h13l7 3v4H75z" fill="#254a48"/><path d="M45 94h13M72 94h13" stroke="#7f9893" stroke-width="4"/></svg>`;

function toast(message, error=false) {
  clearTimeout(toastTimer); $('#toast').textContent = message; $('#toast').className = error ? 'error' : ''; $('#toast').hidden = false;
  toastTimer = setTimeout(() => $('#toast').hidden = true, 5500);
}
async function api(path, body) {
  const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json','X-Fleet-Token':token},body:JSON.stringify(body),signal:AbortSignal.timeout(5000)});
  const data = await response.json();
  if(!response.ok) throw new Error(data.error || '操作失败');
  return data;
}
async function perform(fn) { try { await fn(); await refresh(); } catch(e) { toast(e.message, true); } }
function page(name) {
  $$('.page').forEach(el => el.hidden = el.id !== name);
  $$('.nav').forEach(el => el.classList.toggle('active', el.dataset.page === name));
  if(name === 'settings' && state) renderSettings();
}
$$('[data-page]').forEach(el => el.addEventListener('click', () => page(el.dataset.page)));
$$('[data-goto]').forEach(el => el.addEventListener('click', () => page(el.dataset.goto)));

function renderRobots() {
  $('#robots').innerHTML = state.robots.map((r,i) => `<article class="robot-card ${selected.has(r.id)?'selected':''} ${r.online?'':'offline'}" data-robot="${r.id}"><div class="robot-top"><label><input type="checkbox" aria-label="选择 ${esc(r.name)}" data-select="${r.id}" ${selected.has(r.id)?'checked':''}></label><span class="robot-number">UNIT / 0${i+1}</span></div><div class="robot-visual">${robotSvg}</div><div class="robot-info"><div class="robot-name">${esc(r.name)}</div><div class="robot-id">${esc(r.id)} · 模拟设备</div><div class="robot-state"><span class="state-label">${esc(r.mode)}</span><span>${r.online?r.battery+'%':'—'}</span></div><progress class="battery-meter" aria-label="模拟电量" value="${r.online?r.battery:0}" max="100"></progress></div><div class="robot-bottom"><span>${r.online?'模拟在线':'模拟离线'}</span><strong>${r.owner?'编排占用':'可选择'}</strong></div></article>`).join('');
  updateControls();
}
function updateControls() {
  $('#selected-count').textContent = `已选择 ${selected.size} 台`;
  $$('#actions button').forEach(b => b.disabled = !connected || !selected.size);
  $$('[data-direction]').forEach(b => b.disabled = !connected || selected.size !== 1);
  $('#stop-all').disabled = !connected;
  $('#cancel-run').disabled = !connected || state?.run?.status !== 'running';
}
$('#robots').addEventListener('click', e => {
  const card = e.target.closest('[data-robot]'); if(!card) return;
  if(e.target.closest('label') && e.target.tagName !== 'INPUT') return;
  const id = card.dataset.robot; selected.has(id) ? selected.delete(id) : selected.add(id); renderRobots();
});
$('#select-all').onclick = () => { if(state){selected = new Set(state.robots.map(r=>r.id));renderRobots();} };
$('#select-none').onclick = () => { selected.clear(); if(state) renderRobots(); };
async function send(action, direction) {
  const results = await api('/api/command',{targets:[...selected],action,duration:direction?0.5:Number($('#duration').value),index:Number($('#teach-index').value),direction:direction||'forward'});
  $('#results').innerHTML = results.results.map(r => `<div class="${r.ok?'':'result-error'}">${esc(r.id)} · ${esc(r.message)}</div>`).join('');
}
$('#actions').onclick = e => { const b=e.target.closest('[data-action]'); if(b) perform(()=>send(b.dataset.action)); };
$$('[data-direction]').forEach(b=>b.onclick=()=>perform(()=>send('WALK',b.dataset.direction)));
$('#stop-all').onclick = ()=>perform(async()=>{await api('/api/stop-all',{});toast('已停止全部模拟任务；不是实机急停');});
$('#cancel-run').onclick = ()=>perform(async()=>{await api('/api/cancel',{});toast('已取消模拟编排');});

function runHtml() {
  const r = state.run;
  if(!r) return '<div class="empty"><div class="empty-icon">≋</div>尚无运行中的编排<br>创建一段动作，让五台机器人一起参与。</div>';
  const labels={running:'模拟运行中',completed:'模拟计时结束',cancelled:'已取消',failed:'已中止'};
  return `<div class="run-box"><div class="run-meta"><span>${labels[r.status]}</span><span>步骤 ${r.step} / ${r.steps.length}</span></div><strong>${esc(r.name)}</strong><p>${esc(r.message)}</p><progress value="${r.step}" max="${r.steps.length}" aria-label="编排步骤进度"></progress></div>`;
}
function renderLogs() {
  $('#recent-logs').innerHTML = state.logs.slice(0,4).map(l=>`<div class="activity-item"><time>${timeText(l.at)}</time><p>${esc(l.message)}</p></div>`).join('');
  $('#log-table').innerHTML = filteredLogs().map(l=>`<tr><td>${timeText(l.at,true)}</td><td><span class="pill">${kinds[l.kind]||esc(l.kind)}</span></td><td>${esc(l.message)}</td></tr>`).join('') || '<tr><td colspan="3">暂无符合条件的记录</td></tr>';
}
const filteredLogs=()=>state.logs.filter(l=>$('#log-filter').value==='all'||l.kind===$('#log-filter').value);
$('#log-filter').onchange=()=>state&&renderLogs();
$('#export-logs').onclick=()=>{
  if(!state) return;
  const blob = new Blob([JSON.stringify(filteredLogs(),null,2)],{type:'application/json'}), url=URL.createObjectURL(blob), a=document.createElement('a');
  a.href=url;a.download='bumi-simulation-logs.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
function renderPrograms() {
  $('#program-list').innerHTML = state.programs.map(p=>`<div class="program-item"><div><h3>${esc(p.name)}</h3><p>${p.steps.length} 个步骤 · ${p.steps.reduce((n,s)=>n+s.duration,0).toFixed(1)} 秒 · 模拟执行</p></div><button class="secondary" data-run="${p.id}" ${state.run?.status==='running'||!connected?'disabled':''}>运行模拟</button></div>`).join('') || '<div class="empty">还没有编排。<br>在左侧添加步骤并保存。</div>';
  $('#run-overview').innerHTML=runHtml();$('#run-programs').innerHTML=runHtml();
}
$('#program-list').onclick=e=>{const b=e.target.closest('[data-run]');if(b)perform(async()=>{await api('/api/run',{id:b.dataset.run});toast('模拟编排已启动');});};
function renderSteps() {
  $('#steps').innerHTML=steps.map((s,i)=>`<div class="step" data-step="${i}"><div class="step-head"><strong>步骤 ${i+1}</strong><div><button class="text-button" data-up="${i}" ${i===0?'disabled':''}>上移</button><button class="text-button" data-remove="${i}">移除</button></div></div><div class="step-fields"><label>动作<select data-field="action">${Object.entries(actions).map(([k,v])=>`<option value="${k}" ${s.action===k?'selected':''}>${v}</option>`).join('')}</select></label><label>时长 / 秒<input data-field="duration" type="number" min="0.1" max="60" step="0.1" value="${s.duration}"></label><label>示教编号<input data-field="index" type="number" min="1" max="999" value="${s.index}"></label></div><div class="target-options">${[1,2,3,4,5].map(n=>`<label><input type="checkbox" data-target="bumi-0${n}" ${s.targets.includes('bumi-0'+n)?'checked':''}>0${n} 号</label>`).join('')}</div></div>`).join('');
}
$('#add-step').onclick=()=>{if(steps.length>=30)return toast('最多 30 个步骤',true);steps.push({action:'CHEER',duration:3,index:1,targets:['bumi-01','bumi-02','bumi-03','bumi-04','bumi-05']});renderSteps();};
$('#steps').onchange=e=>{const box=e.target.closest('[data-step]');if(!box)return;const s=steps[Number(box.dataset.step)];if(e.target.dataset.field){const f=e.target.dataset.field;s[f]=f==='action'?e.target.value:Number(e.target.value);}if(e.target.dataset.target){const id=e.target.dataset.target;s.targets=e.target.checked?[...s.targets,id]:s.targets.filter(x=>x!==id);}};
$('#steps').onclick=e=>{const remove=e.target.closest('[data-remove]'),up=e.target.closest('[data-up]');if(remove){steps.splice(Number(remove.dataset.remove),1);renderSteps();}if(up){const i=Number(up.dataset.up);[steps[i-1],steps[i]]=[steps[i],steps[i-1]];renderSteps();}};
$('#save-program').onclick=()=>perform(async()=>{await api('/api/programs',{name:$('#program-name').value,steps});toast('编排已保存到本地');});

function renderSettings() {
  $('#settings-list').innerHTML=state.robots.map(r=>`<form class="panel setting-row" data-settings="${r.id}"><div class="identity">${r.id}<small>模拟接入</small></div><label>设备名称<input name="name" maxlength="30" value="${esc(r.name)}" required></label><label>实机 IP / 地址（预留）<input name="ip" maxlength="100" placeholder="尚未配置" value="${esc(r.ip)}"></label><label class="online-toggle"><input type="checkbox" name="online" ${r.online?'checked':''}>模拟在线</label><button class="secondary" type="submit">保存</button></form>`).join('');
}
$('#settings-list').onsubmit=e=>{e.preventDefault();const form=e.target;perform(async()=>{await api('/api/robots',{id:form.dataset.settings,name:form.elements.name.value,ip:form.elements.ip.value,online:form.elements.online.checked});toast('配置已保存，仍为模拟模式');});};
let refreshPending = false, robotSignature = '';
async function refresh() {
  if(refreshPending) return; refreshPending=true;
  try {
    const response=await fetch('/api/state',{signal:AbortSignal.timeout(3000)});if(!response.ok)throw new Error('连接异常');
    state=await response.json();connected=true;$('#connection').textContent='本地服务已连接';
    $('#online-count').innerHTML=state.robots.filter(r=>r.online).length+'<small>/ 5 台</small>';
    const online=state.robots.filter(r=>r.online);
    $('#battery-average').innerHTML=online.length?Math.round(online.reduce((n,r)=>n+r.battery,0)/online.length)+'<small>%</small>':'—';
    $('#busy-count').innerHTML=state.robots.filter(r=>r.online&&(r.owner||r.mode!=='待机')).length+'<small>台</small>';
    const signature=JSON.stringify(state.robots);if(signature!==robotSignature){renderRobots();robotSignature=signature;}
    renderPrograms();renderLogs();updateControls();
  } catch(e) {
    connected=false;$('#connection').textContent='本地服务断开 · 状态已过期';updateControls();
    $('#online-count').textContent='—';$('#battery-average').textContent='—';$('#busy-count').textContent='—';
    $$('#program-list button').forEach(b=>b.disabled=true);
    $$('.robot-card').forEach(c=>{c.classList.add('offline');c.querySelector('.state-label').textContent='状态已过期';});
    robotSignature='';
  } finally {refreshPending=false;}
}
async function boot() {
  try{const response=await fetch('/api/session');token=(await response.json()).token;await refresh();}catch(e){toast('本地服务连接失败，请刷新页面',true);}
  $('#add-step').click();updateControls();
  setInterval(refresh,1000);setInterval(()=>$('#clock').textContent=timeText(new Date(),true),1000);
}
boot();
