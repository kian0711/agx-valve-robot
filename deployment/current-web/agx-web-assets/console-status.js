(function(){
'use strict';
function summaries(arm,chassis){
 const t=arm?.telemetry||{},out=[];
 out.push(['底盘连接',chassis==null?'读取失败':chassis.connected===true?'已连接':'未连接',chassis?.connected===true?'ok':'warn']);
 out.push(['地图定位',chassis?.localization?.valid===true?'有效':chassis?.running===false?'未启动':'无有效定位',chassis?.localization?.valid===true?'ok':'warn']);
 const b=chassis?.battery_percent,valid=typeof b==='number'&&Number.isFinite(b)&&b>=0&&b<=100&&chassis.connected===true;
 out.push(['电量',valid?b.toFixed(0)+'%':'未知',valid&&b<20?'bad':valid?'ok':'warn']);
 out.push(['机械臂反馈',t.fresh===true?'在线':'未取得新鲜反馈',t.fresh===true?'ok':'warn']);
 // Never infer readiness from process/service health or a zero error code alone.
 out.push(['机械臂执行',arm?.execution_ready===true&&t.fresh===true?'后端报告就绪':'未就绪',arm?.execution_ready===true&&t.fresh===true?'ok':'warn']);
 out.push(['开机回位',arm?.boot_home?.ready===true?'已核验':arm?.boot_home?.message||'待核验',arm?.boot_home?.ready===true?'ok':'warn']);
 if(arm?.limit_recovery?.phase==='failed')out.push(['限位恢复记录',arm.limit_recovery.message||'存在失败记录，请核对当前状态','bad']);
 if(arm?.planning_reason)out.push(['规划提示',arm.planning_reason,'warn']);
 return out;
}
if(typeof module!=='undefined'&&module.exports){module.exports={summaries};return;}
if(window.__agxUnifiedStatus)return;window.__agxUnifiedStatus=true;
const panel=document.createElement('section');panel.setAttribute('aria-label','统一设备状态');
panel.style.cssText='box-sizing:border-box;margin:12px auto;padding:12px 16px;max-width:1500px;border:1px solid #ded8d5;border-radius:12px;background:#fff;font:14px/1.5 sans-serif;color:#333';
const heading=document.createElement('strong');heading.textContent='设备状态';
const stamp=document.createElement('span');stamp.style.cssText='margin-left:12px;color:#666;font-size:12px';stamp.textContent='正在读取…';
const items=document.createElement('div');items.style.cssText='display:flex;gap:8px;flex-wrap:wrap;margin-top:8px';
const note=document.createElement('small');note.textContent='状态栏仅作说明；原有控制条件和安全互锁仍然生效。';note.style.color='#666';
panel.append(heading,stamp,items,note);
const main=document.querySelector('main')||document.querySelector('.network-wrap')||document.querySelector('.page-header')?.parentElement;
const topbar=document.querySelector('.app-topbar');
if(topbar){
 panel.classList.add('agx-pinned-status');
 const style=document.createElement('style');
 style.textContent=`
 .app-topbar .agx-pinned-status{width:calc(100% - 56px);max-width:1544px!important;margin:0 auto 12px!important;padding:10px 14px!important;max-height:30vh;overflow:auto;box-shadow:none;font-size:12px!important}
 .app-topbar .agx-pinned-status>div{margin-top:6px!important;gap:6px!important}
 .app-topbar .agx-pinned-status>small{display:block;margin-top:3px;font-size:11px}
 html{scroll-padding-top:260px}
 @media(min-width:1200px){.ops-shell{grid-template-areas:'heading heading' 'connection connection' 'live operation' 'points operation' 'footer footer';grid-template-rows:auto auto max-content 1fr auto}}
 @media(max-width:760px){.app-topbar .agx-pinned-status{width:calc(100% - 32px);margin-bottom:10px!important;padding:8px 10px!important}html{scroll-padding-top:340px}}
 `;
 document.head.append(style);topbar.append(panel);
}else if(main)main.prepend(panel);else (document.querySelector('header')||document.body.firstElementChild)?.after(panel);
let busy=false,timer=null,closed=false,controllers=[];
async function read(path){const c=new AbortController();controllers.push(c);const timeout=setTimeout(()=>c.abort(),6000);try{const r=await fetch(path,{credentials:'same-origin',cache:'no-store',signal:c.signal});if(!r.ok||r.redirected||!r.headers.get('content-type')?.includes('application/json'))throw Error('登录或连接失效');return await r.json();}finally{clearTimeout(timeout);}}
async function refresh(){if(busy||closed||document.hidden)return;busy=true;controllers=[];try{const results=await Promise.allSettled([read('/api/arm/status'),read('/api/dog-ops/state')]);if(closed||document.hidden)return;const arm=results[0].status==='fulfilled'?results[0].value:null,body=results[1].status==='fulfilled'?results[1].value:null;const chassis=body?.ok===true?body.data:null;const failed=!arm||!chassis;stamp.textContent=(failed?'部分状态读取失败，请检查登录和连接 · ':'更新于 ')+new Date().toLocaleTimeString();items.replaceChildren();for(const [label,value,level] of summaries(arm,chassis)){const tag=document.createElement('span');tag.style.cssText='padding:4px 8px;border-radius:6px;max-width:100%;overflow-wrap:anywhere;background:'+({ok:'#edf7f0',warn:'#fff5df',bad:'#fff0f0'}[level]);tag.textContent=label+'：'+value;items.append(tag);}}catch(_){stamp.textContent='状态读取失败，请检查连接';}finally{busy=false;controllers=[];if(!closed&&!document.hidden)timer=setTimeout(refresh,5000);}}
function pause(){clearTimeout(timer);controllers.forEach(c=>c.abort());stamp.textContent='暂停更新，返回页面后重新读取';}
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();else refresh();});window.addEventListener('pagehide',()=>{closed=true;pause();});window.addEventListener('pageshow',()=>{closed=false;refresh();});refresh();
})();
