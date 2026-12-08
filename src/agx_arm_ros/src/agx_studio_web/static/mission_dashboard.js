/* Presentation only. Preserve control nodes/listeners; read status, never issue commands. */
(()=>{'use strict';
function mount(){
 if(!(['/studio','/dog-ops','/network','/hm-motor'].includes(location.pathname)||(location.pathname==='/map3d/view'&&new URLSearchParams(location.search).get('demo')==='fire')))return;
 if(document.body.dataset.missionDashboard)return;
 if(new URLSearchParams(location.search).get('embed')==='execution'){document.body.dataset.missionDashboard='true';document.body.classList.add('mission-embedded');return;}
 if(!document.querySelector('.app-topbar'))return;
 document.body.dataset.missionDashboard='true';
 const make=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text)n.textContent=text;return n;};
 const bar=document.querySelector('.app-topbar-inner');
 const title=make('div','mission-title','机器人巡检控制系统');title.append(make('small','','ROBOT INSPECTION / CONTROL CENTER'));bar.append(title);
 const clock=make('time','mission-clock');bar.append(clock);
 const tick=()=>{const now=new Date();clock.textContent=now.toLocaleTimeString('zh-CN',{hour12:false})+'  /  '+now.toLocaleDateString('zh-CN');};tick();setInterval(tick,1000);

 // Measure the actual header after support tools and network badges mount.
 // Only presentation nodes move; all original listeners and control gates remain.
 const topbar=document.querySelector('.app-topbar');
 const placeTools=()=>{const tools=topbar.querySelector('.product-tools');if(tools&&tools.parentElement!==bar)bar.append(tools);
  const status=topbar.querySelector('.agx-pinned-status'),main=document.querySelector('main,.ops-shell,.network-wrap');
  if(status&&main){const heading=main.querySelector(':scope > .page-header,:scope > .network-heading');if(heading)heading.after(status);else main.prepend(status);}
 };
 const measureHeader=()=>{const height=getComputedStyle(topbar).position==='sticky'?Math.ceil(topbar.getBoundingClientRect().height):0;document.body.style.setProperty('--mission-header',height+'px');};
 placeTools();measureHeader();
 const headerObserver=new MutationObserver(()=>{placeTools();measureHeader();});headerObserver.observe(topbar,{childList:true,subtree:true});
 if('ResizeObserver' in window)new ResizeObserver(measureHeader).observe(topbar);
 window.addEventListener('resize',measureHeader,{passive:true});
 const sidebar=make('aside','mission-sidebar');sidebar.setAttribute('aria-label','控制台导航');
 sidebar.append(make('div','mission-nav-label','WORKSPACE / 工作台'));
 const nav=document.querySelector('.app-nav');if(nav){sidebar.append(nav);}
 const anchors=make('nav','mission-sections');anchors.setAttribute('aria-label','页面功能');
 const studio=location.pathname==='/studio';
 const links=location.pathname==='/map3d/view'?[['#devicePanel','设备接入'],['#view','定位地图']]:location.pathname==='/network'?[['#net-devices','连接状态'],['#net-iface','Wi-Fi 配置']]:location.pathname==='/hm-motor'?[['#feedback','设备反馈'],['#parameters','参数设置'],['#log','操作记录']]:studio?[['#vision','实时监控'],['#arm','机械臂控制'],['#gripper-independent','夹爪控制'],['#savedPosePanel','常用位置'],['#panel-button','按钮识别'],['#saved-photos','影像记录']]:[['#robotLivePanel','实时地图'],['#task-config','任务配置'],['#task-execution','任务执行']];
 for(const [href,label] of links){if(!document.querySelector(href))continue;const a=make('a','',label);a.href=href;anchors.append(a);}sidebar.append(anchors);
 const bottom=make('div','mission-sidebar-foot','涵锐杉科技');bottom.append(make('small','','机器人协同作业平台'));sidebar.append(bottom);document.querySelector('.app-topbar').after(sidebar);
 const modelStatus=document.querySelector('#armModelStatus');
 if(modelStatus){const details=make('details','studio-details mission-model-details');details.append(make('summary','','模型加载信息'));modelStatus.before(details);details.append(modelStatus);}
 if(!['/studio','/dog-ops'].includes(location.pathname))return;
 const summary=make('section','mission-summary');summary.setAttribute('aria-label','设备实时概览');
 const heading=make('div','mission-panel-heading');heading.append(make('h2','','设备状态'),make('span','mission-live-label','实时反馈'));summary.append(heading);
 const device=make('div','mission-device');device.innerHTML='<svg viewBox="0 0 180 115" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="2"><path d="M16 96H162M36 92V70L50 58H126L141 70V92M53 58V47H121V58M65 47V32L88 20L109 31V47M88 20V9M72 9H102M57 70L51 92M119 70L126 92"/><rect x="71" y="33" width="34" height="9" rx="4"/><path d="M35 102H57M120 102H144"/></g></svg>';
 device.append(make('strong','','NERO · AGX'),make('span','','四足平台 / 七轴机械臂'));summary.append(device);
 const metrics=make('dl','mission-metrics');const refs={};
 for(const [key,label] of [['arm','机械臂状态'],['gripper','夹爪开口'],['home','开机回位'],['control','规划就绪'],['fresh','反馈状态'],['owner','点动会话'],['stop','停止状态']]){metrics.append(make('dt','',label));refs[key]=make('dd','','读取中');metrics.append(refs[key]);}summary.append(metrics);
 const note=make('p','mission-update','等待设备反馈');note.setAttribute('role','status');summary.append(note);
 const usbNotice=make('p','mission-update');usbNotice.setAttribute('role','alert');usbNotice.hidden=true;summary.append(usbNotice);
 const checkUsb=async()=>{
  try{const r=await fetch('/api/runtime-health',{cache:'no-store',signal:AbortSignal.timeout(4000)});if(!r.ok)throw Error();
   const h=await r.json(),u=h.usb;usbNotice.hidden=u?.state==='healthy';
   usbNotice.textContent=u?.reason||'USB 监测未就绪';usbNotice.style.color=u?.state==='blocked'?'#b42318':'#856404';
  }catch{usbNotice.hidden=false;usbNotice.textContent='设备状态读取失败，请检查连接';}
 };
 checkUsb();setInterval(checkUsb,5000);
 const healthButton=make('button','','健康检查');healthButton.type='button';healthButton.className='secondary';
 const healthText=make('pre','mission-health');healthText.style.cssText='white-space:pre-wrap;font-size:12px;max-width:100%';healthText.hidden=true;
 healthButton.addEventListener('click',async()=>{healthButton.disabled=true;healthText.hidden=false;healthText.textContent='检查中…';
  try{const r=await fetch('/api/runtime-health',{cache:'no-store',signal:AbortSignal.timeout(4000)});if(!r.ok)throw Error();
   const h=await r.json();healthText.textContent=[
    '反馈：'+(h.feedback_fresh?'实时':'过期')+' · 故障：'+(h.arm_fault??'未知'),
    '开机回位：'+(h.boot_ready?'已核验':'未完成'),
    'USB/CAN：'+(h.usb?.reason||'监测未就绪'),
    '夹爪：'+(h.gripper_fresh?'实时':'过期')+' / '+(h.gripper_width_mm??'—')+' mm',
    '可用内存：'+h.available_mb+' MB · 1分钟负载：'+h.load_1m,
    '预览编码上限：'+h.preview.max_hz+' 帧/秒',
    '记录指纹：'+(h.recorded_fingerprint||'未记录'),
    '指纹仅代表记录时磁盘版本，完整核对使用统一入口健康检查'
   ].join('\n');
  }catch{healthText.textContent='检查失败，不能确认当前状态';}finally{healthButton.disabled=false;}
 });summary.append(healthButton,healthText);
 const tables=make('section','mission-joints card');tables.append(make('div','mission-panel-heading','关节实时数据'));
 const table=make('table','mission-table');table.innerHTML='<thead><tr><th scope="col">关节</th><th scope="col">角度 / °</th><th scope="col">反馈</th></tr></thead>';
 const tbody=make('tbody');const cells=[];for(let i=1;i<=7;i++){const tr=make('tr');tr.append(make('th','','JOINT 0'+i));const value=make('td','','—'),state=make('td','','等待');tr.append(value,state);tbody.append(tr);cells.push([value,state]);}table.append(tbody);tables.append(table);
 const vision=document.querySelector('#vision');
 if(studio&&vision){
  const grid=vision.querySelector(':scope > .grid');if(grid){grid.classList.add('mission-video-grid');grid.append(summary);const xyz=grid.querySelector(':scope > .xyz-panel');if(xyz){const row=make('div','mission-data-row');xyz.classList.add('mission-coordinates');row.append(xyz,tables);grid.after(row);}}
  const gripper=document.querySelector('#gripper-independent');if(gripper){const help=gripper.querySelector('details[open]');if(help)help.open=false;}
 }else{const shell=document.querySelector('.ops-shell');if(shell){const strip=document.querySelector('.connection-strip');strip?.after(summary);summary.classList.add('mission-summary-wide');}}
 let stopped=false,pending=false,timer;const schedule=()=>{clearTimeout(timer);timer=setTimeout(refresh,2000);};window.addEventListener('pagehide',()=>{stopped=true;clearTimeout(timer);});window.addEventListener('pageshow',e=>{if(e.persisted){stopped=false;refresh();}});
 async function refresh(){
  if(stopped)return;if(document.hidden||pending){schedule();return;}pending=true;
  try{
   const r=await fetch('/api/arm/status',{cache:'no-store',signal:AbortSignal.timeout(3000)});if(!r.ok)throw Error('unavailable');
   const d=await r.json(),t=d.telemetry||{},g=t.gripper||{};const fresh=t.fresh===true;
   refs.arm.textContent=!fresh?'反馈过期':t.arm_status===0&&t.error===0?'无故障':'状态异常';
   refs.gripper.textContent=g.fresh&&Number.isFinite(g.width_mm)?g.width_mm.toFixed(1)+' mm':'—';
   refs.home.textContent=d.boot_home?.ready?'已完成':'待核验';refs.control.textContent=d.execution_ready?'就绪':'未就绪';refs.fresh.textContent=fresh?'实时':'已过期';
   refs.owner.textContent=fresh?(d.jog_session?.state==='idle'?'空闲':String(d.jog_session?.client||'未知会话')):'反馈过期';
   refs.stop.textContent=!fresh?'未确认':t.stop_pending||d.jog_session?.state==='stopping'?'等待停稳':t.holding||t.controller_active?'控制中':'无点动输入';
   refs.arm.dataset.good=String(fresh&&t.arm_status===0&&t.error===0);refs.fresh.dataset.good=String(fresh);
   cells.forEach(([v,s],i)=>{const q=t.joints?.['joint'+(i+1)];v.textContent=fresh&&Number.isFinite(q)?(q*180/Math.PI).toFixed(2):'—';s.textContent=!fresh?'过期':Number.isFinite(q)?'已更新':'缺失';});
   note.textContent='最近更新 '+new Date().toLocaleTimeString('zh-CN',{hour12:false});summary.dataset.stale=String(!fresh);
  }catch{summary.dataset.stale='true';Object.values(refs).forEach(n=>{n.textContent='读取失败';delete n.dataset.good;});cells.forEach(([v,s])=>{v.textContent='—';s.textContent='离线';});note.textContent='连接中断 · 当前不是实时状态';}
  finally{pending=false;if(!stopped)schedule();}
 }refresh();
}
function ready(){if(document.readyState==='loading')return;try{mount();}finally{document.documentElement.classList.remove('mission-pending');}}
document.addEventListener('readystatechange',ready);ready();
})();
