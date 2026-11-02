(function(){
'use strict';
function angles(p){return p&&p.valid===true&&[p.yaw,p.pitch].every(x=>typeof x==='number'&&Number.isFinite(x));}
function target(p,action){if(!angles(p))throw Error('云台角度反馈无效');return {yaw:p.yaw+({left:-2,right:2}[action]||0),pitch:p.pitch+({up:2,down:-2}[action]||0)};}
function reached(p,t){return angles(p)&&Math.abs(p.yaw-t.yaw)<=0.6&&Math.abs(p.pitch-t.pitch)<=0.6;}
if(typeof module!=='undefined'&&module.exports){module.exports={angles,target,reached};return;}
const panel=document.getElementById('gimbalControls'),status=document.getElementById('gimbalControlState');
if(!panel||!status)return;
let pending=false,generation=0;
async function api(path,data){const c=new AbortController(),timer=setTimeout(()=>c.abort(),5000);try{const r=await fetch(path,{cache:'no-store',credentials:'same-origin',signal:c.signal,...(data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})});if(r.status===401||r.redirected)throw Error('登录已失效，请刷新并重新登录');const j=await r.json();if(!r.ok||!j.ok)throw Error(j.message||'请求失败');return j.data;}catch(e){if(e.name==='AbortError')throw Error('请求超时，执行结果未知；不会自动重发，请检查实际位置');throw e;}finally{clearTimeout(timer);}}
function lock(value){pending=value;panel.querySelectorAll('[data-gimbal]').forEach(b=>b.disabled=value&&b.dataset.gimbal!=='stop');}
const format=p=>'水平 '+p.yaw.toFixed(1)+'° · 俯仰 '+p.pitch.toFixed(1)+'°';
for(const button of panel.querySelectorAll('[data-gimbal]')){
 const original=button.onclick;
 if(!['left','right','up','down','stop','restore_home'].includes(button.dataset.gimbal))continue;
 button.onclick=async()=>{
  const action=button.dataset.gimbal;if(pending&&action!=='stop')return;
  const version=++generation;lock(true);status.textContent='正在读取云台实际角度…';
  try{
   if(action==='stop'){await api('/api/gimbal/command',{action});status.textContent='停止请求已接受';return;}
   const before=await api('/api/gimbal/pose');if(!angles(before))throw Error('云台反馈无效，未发送运动请求');
   let goal=action==='restore_home'?await api('/api/gimbal/home'):target(before,action);
   if(!goal||![goal.yaw,goal.pitch].every(x=>typeof x==='number'&&Number.isFinite(x))||goal.yaw < -90||goal.yaw>90||goal.pitch < -30||goal.pitch>30)throw Error('目标角度无效或超出允许范围');
   if(version!==generation)return;
   status.textContent='正在提交云台请求…';await api('/api/gimbal/command',{action});
   let actual=before;const deadline=Date.now()+3500;
   while(version===generation&&Date.now()<deadline){
    actual=await api('/api/gimbal/pose');if(version!==generation)return;
    if(reached(actual,goal)){status.textContent='角度反馈已到位：'+format(actual);return;}
    status.textContent='请求已接受，等待角度反馈：'+(angles(actual)?format(actual):'反馈无效');
    await new Promise(resolve=>setTimeout(resolve,250));
   }
   if(version===generation)status.textContent='未确认到位：'+(angles(actual)?format(actual):'反馈无效')+'。请检查云台，可点击停止；未自动重发。';
  }catch(e){if(version===generation)status.textContent='云台操作：'+e.message;}
  finally{if(version===generation)lock(false);}
 };
}
api('/api/gimbal/pose').then(p=>{if(!pending&&angles(p))status.textContent='云台反馈在线：'+format(p);}).catch(()=>{if(!pending)status.textContent='云台反馈暂不可用，请检查设备连接';});
})();
