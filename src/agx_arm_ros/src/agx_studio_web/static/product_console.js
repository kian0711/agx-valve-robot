(function(){
'use strict';
const PHASES={ready:[0,'配置已就绪。确认任务内容后开始。'],standing:[1,'等待本次站立反馈；请求已接受不代表实际动作已完成。'],confirm_stand:[1,'请现场核对实际站姿后确认。'],localizing:[1,'正在等待定位反馈。'],confirm_localization:[1,'请核对当前位置、朝向与现场一致，再确认继续。'],navigating:[2,'正在前往工作点，等待本次到达反馈。'],confirm_arrival:[2,'请核对实际到位及机械臂工作空间。'],confirm_arm:[3,'请确认机械臂工作空间后继续。'],arm_running:[3,'机械臂正在执行本点动作；完成等待时间也计入此阶段。'],valve_running:[3,'正在执行本点阀门作业。'],confirm_point:[3,'请核对本点动作结果后继续。'],confirm_retract:[4,'请确认机械臂回收路径。'],arm_retracting:[4,'正在收回机械臂，等待回位反馈。'],confirm_travel:[4,'请确认机械臂已收纳，再前往下一点。'],waiting_localization:[4,'本点动作已完成，等待定位恢复后继续。'],done:[5,'任务流程已完成，请核对现场作业结果。'],failed:[-1,'任务已停止。先查看错误和执行记录，处理原因后重新准备任务。'],cancelled:[-1,'任务已取消。重新执行前请核对现场与设备状态。']};
function cleanText(value,max=240){if(typeof value!=='string')return undefined;return value.replace(/(?:Bearer\s+)[\w.\-]+/gi,'Bearer [已隐藏]').replace(/((?:password|passwd|token|secret)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;}]+)/gi,'$1[已隐藏]').slice(0,max);}

function humanizeArmReason(text){
  if(typeof text!=='string'||!text)return text||'';
  const cleaned=cleanText(text,400);
  const rules=[
    [/MoveIt 的 \S+ 与真机相差超过 0\.03 rad/,'规划位置与实际位置不一致，请先点「一键回到初始位置」，或等待同步完成后再微调。'],
    [/frame 未声明/,'该读数与相机坐标不是同一坐标系，不能直接相减。'],
    [/规划服务或控制门未就绪/,'机械臂规划尚未就绪，请先完成「一键启动 · 准备执行」，或等待同步完成。'],
    [/连续点动服务未就绪/,'微调服务尚未就绪，请等待连接恢复后再试。'],
    [/底层驱动未就绪，请先启动机械臂驱动/,'机械臂驱动尚未就绪，请在「设备与模式」中启动驱动，或联系现场维护人员。']
  ];
  for(const [pattern,message] of rules){if(pattern.test(cleaned))return message;}
  return cleaned;
}
function pick(source,keys){const out={};for(const k of keys){const v=source?.[k];if(typeof v==='boolean'||(typeof v==='number'&&Number.isFinite(v)))out[k]=v;else if(typeof v==='string')out[k]=cleanText(v);}return out;}
function safeJob(job){return {...pick(job,['id','phase','point_index','error']),point_count:Array.isArray(job?.profile?.points)?job.profile.points.length:0,events:(Array.isArray(job?.events)?job.events:[]).slice(-20).map(e=>({...pick(e,['at','message'])}))};}
function reportSnapshot(values,release){const arm=values.arm||{},chassis=values.chassis?.data||values.chassis||{},queue=values.queue?.data||{},rawJobs=values.jobs?.data;return {schema_version:1,exported_at:new Date().toISOString(),release:pick(release,['version','branch','base_commit']),arm:{...pick(arm,['execution_ready','jog_ready','servo_driver_active','teach_active']),telemetry:pick(arm.telemetry,['fresh','busy','holding','stop_pending']),boot_home:pick(arm.boot_home,['phase','ready']),saved_pose:pick(arm.saved_pose,['phase','active'])},chassis:{...pick(chassis,['connected','running','battery_percent']),localization:pick(chassis.localization,['valid','source_age_s','receive_age_s']),navigation:pick(chassis.nav_serial,['active','arrived'])},queue:pick(queue,['state','index','error']),jobs:Array.isArray(rawJobs)?rawJobs.slice(0,30).map(safeJob):[],video:pick(values.video,['ok','peers','fps_limit','source_errors']),unavailable:values.unavailable||[]};}
Object.assign(PHASES,{point_stopping_navigation:[2,'到点后先等待导航停止，再执行所选姿态。'],point_posture_running:[2,'正在等待本次站立/坐下执行反馈。'],confirm_point_posture:[2,'请现场确认所选姿态实际完成，确认后继续。'],point_relocalizing:[2,'姿态已确认，正在恢复并核对工作点定位。']});
function progress(job){const p=PHASES[job?.phase]||[-1,'正在等待任务状态。'];return {step:p[0],message:p[1],phase:job?.phase||'unknown'};}
function singleFlight(){const pending=new Set();return async function(key,fn){if(pending.has(key))return {duplicate:true};pending.add(key);try{return {value:await fn()};}finally{pending.delete(key);}};}
const core={cleanText,pick,safeJob,reportSnapshot,progress,singleFlight,humanizeArmReason};
window.agxHumanizeArmReason=humanizeArmReason;
if(typeof module!=='undefined'&&module.exports){module.exports=core;return;}
function start(){
 if(window.agxProduct)return;
 const topbar=document.querySelector('.app-topbar');if(!topbar)return;
 let release={};try{release=JSON.parse(document.getElementById('agx-release-info')?.textContent||'{}');}catch{}
 const make=(tag,text,cls)=>{const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e;};
 const tools=make('div',null,'product-tools');tools.setAttribute('aria-label','控制台支持工具');
 tools.append(make('span','控制台 '+(release.version||'版本未知'),'product-release'));
 const help=make('button','使用帮助'),diagnostic=make('button','诊断报告');help.type=diagnostic.type='button';tools.append(help,diagnostic);topbar.append(tools);
 const dialog=make('dialog',null,'product-dialog');dialog.setAttribute('aria-labelledby','productDialogTitle');document.body.append(dialog);
 let previousFocus=null,exportBusy=false;
 function open(title){previousFocus=document.activeElement;dialog.replaceChildren();const close=make('button','关闭','product-close');close.type='button';close.onclick=()=>dialog.close();const heading=make('h2',title);heading.id='productDialogTitle';dialog.append(close,heading);dialog.showModal();close.focus();}
 dialog.addEventListener('close',()=>previousFocus?.focus());
 help.onclick=()=>{open('控制台使用帮助');const common=[['页面异常','状态读取失败时会单独提示“当前不是实时状态”；不要把旧数据显示当作正在更新。操作未完成时请等待提示，不要连续重复点击。'],['版本与诊断','诊断报告仅保存到当前电脑，包含软件版本、状态摘要和最近任务事件，不包含账号密码、相机画面或地图坐标。'],['软件版本',(release.version||'未知')+' · '+(release.branch||'未知分支')]];const studio=[['画面与识别','上方显示实时画面和阀门识别结果。若提示“当前不是实时状态”，请检查网络或相机后等待自动重试，不要根据过期画面做判断。'],['开机回位','设备上电后，请先确认现场已清场，再点击「一键回到初始位置」完成开机回位核验。网页不会代替你自动回位或自动使能。'],['停止与确认','需要中止时点击「停止运动」。停止后请等待页面确认停稳，再开始下一步。'],['拖动示教','进入示教前请托住机械臂。示教过程中请不要关闭、刷新或强退网页，以免控制连接中断。退出示教后，等待微调恢复再操作。'],['一键姿态','「一键回到初始位置」和常用作业位置会让机械臂真实运动。执行前请确认运动范围内无人、底盘已停止、急停可用。按钮不可用时，页面会说明原因。'],['云台','云台每次微调 2°。保存开机位只记录当前实际角度，不会立刻转动；开机回位只在设备重新启动时执行一次，刷新网页不会触发。']];const queue=[['任务配置','先选择地图和工作点，设置各点动作及完成后的等待时间，再保存配置。创建任务时会生成独立快照，修改配置不会改动已创建任务。'],['任务执行','在任务队列选择任务，按页面提示完成准备与确认。阶段条表示软件流程，不替代现场动作核验。']];const sections=(location.pathname==='/studio'?studio:queue).concat(common);for(const [title,text] of sections)dialog.append(make('h3',title),make('p',text));};
 async function read(path){const c=new AbortController(),timer=setTimeout(()=>c.abort(),4000);try{const r=await fetch(path,{credentials:'same-origin',cache:'no-store',signal:c.signal});if(!r.ok||r.redirected||!r.headers.get('content-type')?.includes('application/json'))throw Error('读取失败');const d=await r.json();if(d.ok===false)throw Error('读取失败');return d;}finally{clearTimeout(timer);}}
 function download(data,name){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json;charset=utf-8'}));const a=make('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 diagnostic.onclick=()=>{open('导出诊断报告');dialog.append(make('p','报告仅下载到当前电脑，不会自动上传。包含版本、连接状态、任务阶段和最近执行记录；不包含账号密码、相机画面或地图坐标。'));const status=make('p','部分接口不可用时仍可导出，报告会标明缺失项。','product-detail');const save=make('button','生成并下载报告','product-primary');dialog.append(status,save);save.onclick=async()=>{if(exportBusy)return;exportBusy=true;save.disabled=true;status.textContent='正在收集只读状态…';const routes={arm:'/api/arm/status',chassis:'/api/dog-ops/state',queue:'/api/dog-ops/queue',jobs:'/api/dog-ops/jobs',video:'/api/arm-video/health'};try{const results=await Promise.allSettled(Object.values(routes).map(read));const values={unavailable:[]};Object.keys(routes).forEach((key,i)=>{if(results[i].status==='fulfilled')values[key]=results[i].value;else values.unavailable.push(key);});const report=reportSnapshot(values,release);report.page=location.pathname;download(report,'hrs-diagnostic-'+new Date().toISOString().replace(/[:.]/g,'-')+'.json');status.textContent=values.unavailable.length?'报告已生成；以下状态未取得：'+values.unavailable.join('、'):'报告已生成，请查看浏览器下载列表。';}catch{status.textContent='报告未能生成，请稍后重试。';}finally{exportBusy=false;save.disabled=false;}};};
 const summary=document.getElementById('jobSummary');let bar,next;
 if(summary){bar=make('ol',null,'product-progress');bar.setAttribute('aria-label','当前点的任务阶段');next=make('div','选择任务后查看当前阶段与下一步。','product-next');next.setAttribute('role','status');summary.before(bar);summary.after(next);}
 function renderProgress(job){if(!bar)return;const p=progress(job);bar.replaceChildren(...['配置','准备','到点','作业','回收','完成'].map((label,i)=>{const e=make('li',label);if(p.step===i)e.setAttribute('aria-current','step');e.dataset.complete=String(p.step>i);return e;}));next.textContent=p.message;next.dataset.state=p.phase;}
 document.addEventListener('agx-job-updated',e=>renderProgress(e.detail));
 window.agxProduct={...core,release,download,renderProgress};
 if('ResizeObserver' in window)new ResizeObserver(()=>{document.documentElement.style.scrollPaddingTop=(Math.ceil(topbar.getBoundingClientRect().height)+16)+'px';}).observe(topbar);
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});else start();
})();
