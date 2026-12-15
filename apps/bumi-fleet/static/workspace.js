'use strict';
const stage=$('#stage'), cursor=$('#cursor'), policy=$('#policy');
let frame=0, drag=null, replayTimer, faultPage=1, faultRequest=0, faultData, previousGroups='', lastFaultId;
const durationOf=s=>Math.max(.1,Math.min(60,Number(s.duration)||.1));
const totalTime=()=>steps.reduce((n,s)=>n+durationOf(s),0);
function surface(canvas){
  const w=canvas.clientWidth,h=canvas.clientHeight,scale=window.devicePixelRatio||1;
  canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
  const c=canvas.getContext('2d');c.scale(scale,scale);return {c,w,h};
}
function pose(c,x,y,a,t,size=1){
  c.save();c.translate(x,y);c.scale(size,size);
  const beat=Math.sin(t*5),dance=a?.startsWith('DANCE'), moving=a&&a!=='STOP'&&a!=='PLAYTEACH';
  const lean=dance ? .18*beat : 0;
  c.lineCap='round';c.lineWidth=6;c.strokeStyle=moving?'#285fa8':'#8b98aa';
  const line=(ax,ay,bx,by)=>{c.beginPath();c.moveTo(ax,ay);c.lineTo(bx,by);c.stroke();};
  for(const d of [-1,1]){
    const lift=dance?Math.max(0,d*beat)*8:0;
    line(d*5,4,d*9,16-lift);line(d*9,16-lift,d*10,30-lift);
  }
  c.rotate(lean);c.fillStyle=c.strokeStyle;c.fillRect(-10,-19,20,26);
  for(const d of [-1,1]){
    const angle=a==='CHEER'?2.25+.4*beat:a==='SWING'&&d===1?2.1+.65*beat:a==='SHAKE'&&d===1?1.25+.12*beat:dance?(a==='DANCE1'?2:a==='DANCE2'?.9:1.5)+d*beat:.28;
    const dx=d*Math.sin(angle),dy=Math.cos(angle);
    if(a==='TEAR'&&d===1){line(10,-15,20,-19);line(20,-19,6+beat*3,-28);continue;}
    line(d*10,-15,d*10+dx*13,-15+dy*13);
    line(d*10+dx*13,-15+dy*13,d*10+dx*23,-15+dy*24);
  }
  c.fillRect(-9,-37,18,14);c.fillStyle='#e7f3ff';c.fillRect(-6,-33,12,4);c.restore();
}
function previewPose(action){
  const canvas=$('#single-pose'), start=performance.now();
  function tick(){
    if(!canvas.isConnected||!$('#modal').open)return;
    const {c,w}=surface(canvas);
    pose(c,w/2,59,action,(performance.now()-start)/1000,1.35);
    if(action==='PLAYTEACH'){c.fillStyle='#334860';c.fillText('示教 #'+$('#teach-index').value+' · 无关节轨迹',8,15);}
    requestAnimationFrame(tick);
  }
  tick();
}
function drawPlan(){
  if(currentPage!=='programs'||!stage.clientWidth)return;
  const {c,w}=surface(stage), total=totalTime(), left=61, span=w-left-10;
  cursor.max=total;const at=Number(cursor.value);
  let offset=0,active;
  c.font='13px "Microsoft YaHei"';c.textAlign='center';
  ids.forEach((id,i)=>{
    c.fillStyle='#47556a';c.fillText(id.slice(-2)+' 号',28,136+i*24);
    c.fillStyle='#f2f5f9';c.fillRect(left,121+i*24,span,20);
  });
  steps.forEach((s,i)=>{
    const len=durationOf(s),x=left+span*offset/total,dx=span*len/total;
    const current=at>=offset&&(at<offset+len||(at===total&&i===steps.length-1));
    if(current)active={s,start:offset};
    ids.forEach((id,j)=>{
      if(!s.targets.includes(id))return;
      c.fillStyle=current?'#285fa8':'#ceddf1';c.fillRect(x,121+j*24,Math.max(1,dx-1),20);
      const title=actions[s.action]+(s.action==='PLAYTEACH'?' #'+s.index:'');
      c.fillStyle=current?'#fff':'#29486b';
      if(dx>c.measureText(title).width+8)c.fillText(title,x+dx/2,136+j*24);
    });
    offset+=len;
    c.fillStyle='#677b97';c.fillRect(x+dx-1,113,1,125);
    if(dx>50)c.fillText(offset.toFixed(1)+'s',x+dx-18,108);
  });
  ids.forEach((id,i)=>{
    const x=w*(i+.5)/5,action=active?.s.targets.includes(id)?active.s.action:null;
    pose(c,x,49,action,at-(active?.start||0),Math.min(1,w/400));
    c.fillStyle='#273c58';c.fillText(id.slice(-2)+' · '+(actions[action]||'待机'),x,96,w/5-3);
  });
  c.fillStyle='#c24a32';c.fillRect(left+span*at/(total||1),112,2,128);
  $('#position').textContent=at.toFixed(1)+' / '+total.toFixed(1)+' 秒';
}
function stopPreview(){
  cancelAnimationFrame(frame);frame=0;$('#play-plan').textContent='播放草稿';clearInterval(replayTimer);
}
$('#play-plan').onclick=()=>{
  if(frame)return stopPreview();
  if(!steps.length)return toast('请先添加动作',true);
  if(Number(cursor.value)>=totalTime())cursor.value=0;
  const base=performance.now()-Number(cursor.value)*1000;
  $('#play-plan').textContent='暂停预览';
  const tick=()=>{cursor.value=(performance.now()-base)/1000;drawPlan();if((performance.now()-base)/1000>=totalTime())stopPreview();else frame=requestAnimationFrame(tick);};
  tick();
};
$('#rewind-plan').onclick=()=>{stopPreview();cursor.value=0;drawPlan();};
cursor.oninput=()=>{stopPreview();drawPlan();};
window.addEventListener('resize',drawPlan);
stage.onpointerdown=e=>{
  if(!steps.length)return;stopPreview();
  const span=stage.clientWidth-71,total=totalTime(),x=e.offsetX-61;
  let edge=0;
  if(e.offsetY>=110)for(let i=0;i<steps.length;i++){
    edge+=durationOf(steps[i]);
    if(Math.abs(edge/total*span-x)<6){
      drag={i,x:e.clientX,total,span,duration:durationOf(steps[i])};
      stage.setPointerCapture(e.pointerId);return;
    }
  }
  cursor.value=total*x/span;drawPlan();
};
stage.onpointermove=e=>{
  if(!drag)return;
  const s=steps[drag.i];s.duration=Math.max(.1,Math.min(60,Math.round((drag.duration+(e.clientX-drag.x)*drag.total/drag.span)*10)/10));
  renderSteps();stashDraft();
};
stage.onpointerup=stage.onpointercancel=stage.onlostpointercapture=()=>drag=null;

function grid(headers,rows){
  return '<table><thead><tr>'+headers.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+
    (rows.join('')||'<tr><td colspan="'+headers.length+'" class="empty">暂无记录</td></tr>')+'</tbody></table>';
}
function drawGroups(force){
  const key=JSON.stringify(state.robots.map(r=>[r.code,r.name,r.group]));
  if(!force&&key===previousGroups)return;
  previousGroups=key;
  const names=[...new Set(state.robots.map(r=>r.group))];
  $('#group-options').replaceChildren(...names.filter(Boolean).map(v=>new Option(v,v)));
  $('#assignments').innerHTML=state.robots.map(r=>`<label><input type="checkbox" value="${r.id}">${esc(r.name)} · ${esc(r.code)}<small>${esc(r.group||'未分组')}</small></label>`).join('');
  $('#group-list').innerHTML=grid(['分组','成员','操作'],names.map((g,i)=>{
    const members=state.robots.filter(r=>r.group===g);
    return `<tr><td>${esc(g||'未分组')}</td><td>${members.map(r=>esc(r.name)).join('、')}</td><td><button data-members="${i}">选中成员</button> <button data-open="${i}">进入控制台</button></td></tr>`;
  }));
  $('#group-list').onclick=e=>{
    const {members,open}=e.target.dataset;if(members===undefined&&open===undefined)return;
    const group=names[Number(members??open)], targets=state.robots.filter(r=>r.group===group).map(r=>r.id);
    if(open!==undefined){selected=new Set(targets);$('#robot-search').value='';$('#robot-filter').value='all';$('#device-group').value=group;page('overview');renderRobots();}
    else{$$('#assignments input').forEach(i=>i.checked=targets.includes(i.value));$('#assign').elements.group.value=group;}
  };
  $('#assign').hidden=accountRole!=='admin';
}
function assignGroup(group){
  const targets=$$('#assignments input:checked').map(i=>i.value);
  if(!targets.length)return toast('先选择要变更的设备',true);
  confirmTargets(group?'分配到 '+group:'移出分组',targets,()=>perform(async()=>{
    await api('/api/groups',{targets,group});toast('分组已更新');
  }));
}
$('#assign').onsubmit=e=>{e.preventDefault();const group=e.target.elements.group.value.trim();if(group)assignGroup(group);};
$('#ungroup').onclick=()=>assignGroup('');
function drawJobs(){
  const r=state.run;
  $('#job-now').innerHTML=runHtml();
  $('#job-buttons').hidden=!r||!['running','paused'].includes(r.status)||accountRole==='viewer';
  $$('[data-job]').forEach(b=>b.disabled=!connected||pending||(b.dataset.job==='resume'&&r?.status!=='paused')||(b.dataset.job==='pause'&&r?.status!=='running'));
  $('#jobs').innerHTML=grid(['北京时间','任务','目标位置','发起人','状态','操作'],state.queue.map(j=>
    `<tr><td>${timeText(j.due*1000,true)}</td><td>${esc(j.step.name||actions[j.step.action])}</td><td>${j.targets.map(id=>id.slice(-2)).join('、')}</td><td>${esc(j.actor)}</td><td>${!connected?'状态过期':j.due*1000<=Date.now()?'等待就绪':'已预约'}</td><td><button data-dequeue="${j.id}" ${!connected||accountRole==='viewer'?'disabled':''}>取消</button></td></tr>`));
  $('#past-jobs').innerHTML=grid(['启动时间','编排','发起人','进度','结果'],state.history.map(h=>
    `<tr><td>${timeText(h.started_at,true)}</td><td>${esc(h.name)}</td><td>${esc(h.actor||'未记录')}</td><td>${h.step}/${h.steps.length}</td><td>${esc(statuses[h.status])}</td></tr>`));
}
$('#jobs').onclick=$('#queue-list').onclick;
$('#job-buttons').onclick=e=>{if(e.target.dataset.job&&state.run)transport(e.target.dataset.job,state.run.targets);};
async function readFaults(){
  const seq=++faultRequest;
  try{
    const q=new URLSearchParams({page:faultPage,q:$('#fault-query').value,open:$('#only-open').checked?'1':'0'});
    const data=await apiGet('/api/faults?'+q);if(seq!==faultRequest)return;
    faultData=data;faultPage=data.page;
    $('#fault-table').innerHTML=grid(['北京时间','异常事件','处理记录'],data.items.map(x=>
      `<tr><td>${timeText(x.at,true)}</td><td>${esc(x.message)}</td><td>${x.actor?esc(x.actor)+' · '+timeText(x.handled,true)+'<br>'+esc(x.note):accountRole==='viewer'?'未确认':'<button data-ack="'+x.id+'">确认处理</button>'}</td></tr>`));
    $('#fault-pages').textContent=data.total+' 条 · 第 '+data.page+' 页';
    $('#fault-prev').disabled=data.page===1;$('#fault-next').disabled=data.page*20>=data.total;
  }catch(e){toast(e.message,true);}
}
$('#fault-table').onclick=e=>{
  const id=Number(e.target.dataset.ack);if(!id)return;
  modal('确认异常处理',`<p>${esc(faultData.items.find(i=>i.id===id).message)}</p><label>处理备注<input maxlength="200" id="ack-note"></label>`,[
    {label:'返回',fn:closeModal},{label:'记录处理',primary:true,fn:()=>{const note=$('#ack-note').value.trim();if(!note){$('#ack-note').focus();return;}closeModal();perform(async()=>{await api('/api/ack',{event:id,note});await readFaults();});}}]);
};
$('#fault-query').oninput=$('#only-open').onchange=()=>{faultPage=1;readFaults();};
$('#fault-refresh').onclick=readFaults;$('#fault-prev').onclick=()=>{faultPage--;readFaults();};$('#fault-next').onclick=()=>{faultPage++;readFaults();};
$('#export-faults').onclick=()=>faultData&&download(faultData.items,'故障记录.json');
function renderWorkspace(force){
  if(!state)return;
  if(currentPage==='programs'&&force)drawPlan();
  if(currentPage==='groups')drawGroups(force);
  if(currentPage==='dispatch')drawJobs();
  if(currentPage==='faults'){
    const faults=state.robots.filter(r=>!r.online||r.alarm||r.estop||!r.space_ok||r.battery<20||observedAlarm(r));
    $('#current-faults').innerHTML=!connected?'状态过期':faults.map(r=>`<p class="result-error">${esc(r.code)} · ${esc(reasons(r))} ${esc(r.error_code)} ${observedAlarm(r)?esc([...r.link.faults,...(r.link.error_details||[])].join('、')):''}</p>`).join('')||'当前无异常';
    if(force||lastFaultId!==state.logs[0]?.id){lastFaultId=state.logs[0]?.id;readFaults();}
  }
  if(currentPage==='network'){
    $('#link-options').hidden=accountRole!=='admin';
    if(force){policy.elements.slot.replaceChildren(...state.robots.map(r=>new Option(r.code,r.id)));fillPolicy();}
  }
}

function fillPolicy(){
  replayGeneration++;
  const r=state.robots.find(r=>r.id===policy.elements.slot.value);
  if(!r)return;
  for(const [key,value] of Object.entries(r.policy)){
    if(key==='record')policy.elements[key].checked=value;else policy.elements[key].value=key==='port'&&!value?'':value;
  }
  clearInterval(replayTimer);$('#replay').replaceChildren();
}
policy.elements.slot.onchange=fillPolicy;
$('#wifi-defaults').onclick=()=>{policy.elements.username.value='noetix';policy.elements.port.value=2222;};
policy.onsubmit=e=>{
  e.preventDefault();const fields=policy.elements;
  const params={record:fields.record.checked,username:fields.username.value.trim(),port:Number(fields.port.value)};
  for(const k of ['interval','timeout','stale','retry_max'])params[k]=Number(fields[k].value);
  perform(async()=>{await api('/api/policy',{id:fields.slot.value,policy:params});toast('通信参数已保存，下次连接生效');});
};
let replayGeneration=0;
function replay(samples,next=null){
  clearInterval(replayTimer);
  if(!Array.isArray(samples)||samples.length>3600)throw Error('仅支持最多 3,600 帧的采样文件');
  if(!samples.length){$('#replay').textContent='暂无存档。请先开启记录，再连接观察器。';return;}
  const parsed=samples.map(s=>{
    if(typeof s.raw!=='string'||s.raw.length>65536||!Number.isFinite(Date.parse(s.at)))throw Error('采样格式错误');
    const packet=JSON.parse(s.raw);
    if(typeof packet?.code!=='string'||!Number.isInteger(packet.seq))throw Error('采样缺少编号或序号');
    return packet;
  });
  $('#replay').innerHTML='<div class="fleet-toolbar"><button id="replay-start">播放</button><button id="replay-prev">上一帧</button><button id="replay-next">下一帧</button><input id="replay-at" aria-label="回放帧" type="range" min="0" value="0" max="'+(samples.length-1)+'"><button id="save-frames">导出当前段</button>'+(next?'<button id="older-frames">更早记录</button>':'')+'</div><p id="frame-label"></p><pre id="frame-json"></pre>';
  const slider=$('#replay-at');
  function show(){
    const i=Number(slider.value), pkt=parsed[i];
    $('#frame-label').textContent='离线回放 · '+pkt.code+' · '+timeText(samples[i].at,true)+' · 第 '+(i+1)+' / '+samples.length+' 帧';
    if(Number.isInteger(pkt.sample?.workmode)){
      $('#frame-label').textContent+=' · '+(library.modes[pkt.sample.workmode]||'未知模式')+' ('+pkt.sample.workmode+')';
      if(Array.isArray(pkt.sample.motors)){
        for(const motor of pkt.sample.motors){
          if(Number.isInteger(motor?.error)&&motor.error)$('#frame-label').textContent+=' · M'+motor.id+' '+(library.motor_errors[motor.error]||'未知错误')+' 0x'+motor.error.toString(16).toUpperCase();
        }
      }
    }
    $('#frame-json').textContent=JSON.stringify(pkt,null,2);
    $('#replay-prev').disabled=i===0;$('#replay-next').disabled=i===samples.length-1;
  }
  let playing=false;
  function halt(){clearInterval(replayTimer);playing=false;$('#replay-start').textContent='播放';}
  slider.oninput=()=>{halt();show();};
  $('#replay-prev').onclick=()=>{halt();slider.stepDown();show();};
  $('#replay-next').onclick=()=>{halt();slider.stepUp();show();};
  $('#save-frames').onclick=()=>download({samples},'只读采样.json');
  if(next)$('#older-frames').onclick=()=>archive(next);
  $('#replay-start').onclick=()=>{
    if(playing)return halt();
    if(slider.value===slider.max)slider.value=0;
    playing=true;$('#replay-start').textContent='暂停';show();
    replayTimer=setInterval(()=>{slider.stepUp();show();if(slider.value===slider.max)halt();},500);
  };
  show();
}
async function archive(before){
  const slot=policy.elements.slot.value,generation=++replayGeneration;
  try{
    const result=await apiGet('/api/recordings?id='+slot+(before?'&before='+before:''));
    if(slot===policy.elements.slot.value&&generation===replayGeneration)replay(result.items.reverse(),result.next);
  }catch(err){toast(err.message,true);}
}
$('#archive-view').onclick=()=>archive();
$('#replay-file').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  replayGeneration++;
  try{if(file.size>16*1024*1024)throw Error('采样文件上限 16 MB');replay(JSON.parse(await file.text()).samples);}
  catch(err){toast('导入失败 · '+err.message,true);}
  finally{e.target.value='';}
};
