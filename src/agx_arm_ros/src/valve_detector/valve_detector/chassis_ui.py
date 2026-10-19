CHASSIS_HTML = r'''
<section class="card" id="chassis" style="margin-top:30px">
<div class="arm-header"><h2>机器狗移动操作</h2><span>HRSNAV · 地图与工作点</span></div>
<style>
#chassis input:not([type=checkbox]),#chassis select{font:inherit;height:38px;border:1px solid var(--line);border-radius:9px;padding:0 10px;background:white;max-width:100%}
.chassis-layout{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(240px,1fr);gap:14px;margin-top:14px}
.chassis-map{position:relative;background:#f8f8fa;border:1px solid var(--line);border-radius:11px;overflow:auto;height:440px;display:flex;align-items:center;justify-content:center}
#chassisCanvas{display:none;max-width:100%;max-height:100%;width:auto;height:auto;object-fit:contain}
#chassisPoints{max-height:210px;overflow:auto;margin:10px 0}
.chassis-point{display:block;width:100%;text-align:left;border-radius:9px;margin:4px 0;background:#f5f5f7;color:var(--ink)}
.chassis-point.selected{background:#e9f3ff;color:#0071e3;box-shadow:inset 0 0 0 1px #0071e3}
#chassisPose,#chassisNavState{font-size:13px;line-height:1.6;margin-top:9px;white-space:pre-line}
@media(max-width:850px){.chassis-layout{grid-template-columns:1fr}.chassis-map{height:360px}}
</style>
<div class="toolbar"><a href="/dog-ops" style="display:inline-block;padding:11px 18px;border-radius:999px;background:#0071e3;color:#fff;text-decoration:none;font-size:13px">打开工作点任务编排</a><span class="hint">配置相机识别、机械臂操作和多点任务</span></div>
<details style="margin-top:16px"><summary class="subheading" style="cursor:pointer">地图与手动控制</summary>
<div class="toolbar" style="margin-top:14px"><input id="chassisUser" aria-label="底盘账号" value="navsys" autocomplete="username" style="width:140px"><input id="chassisPassword" aria-label="底盘密码" type="password" placeholder="底盘密码" autocomplete="current-password" style="width:150px"><button id="chassisConnect">连接底盘</button><button id="chassisForgetLogin" class="secondary">忘记登录信息</button><span id="chassisConnection" class="status">未连接</span></div>
<div class="chassis-layout"><div>
<div class="toolbar" style="margin-bottom:12px"><select id="chassisMaps" aria-label="选择地图"><option value="">连接后选择地图</option></select><button class="secondary" id="chassisRefresh">刷新地图列表</button></div>
<div class="chassis-map"><span id="chassisMapHint" class="hint">选择已保存的地图，显示地图和点位。</span><canvas id="chassisCanvas" width="1000" height="1000" aria-label="底盘地图俯视图"></canvas></div>
<div id="chassisMapCaption" class="hint">地图显示不代表定位已完成。</div>
</div><div>
<div class="toolbar"><button data-chassis="posture" data-posture="stand">站立</button><button data-chassis="posture" data-posture="sit" class="secondary">坐下</button><button data-chassis="start">启动所选地图导航</button></div>
<div id="chassisNavState">等待底盘状态</div><div id="chassisPose" class="hint">等待位置反馈</div>
<div class="subheading" style="margin-top:18px">选择目标点位</div><div id="chassisPoints">连接后加载点位</div>
<label class="hint"><input type="checkbox" id="chassisLocationChecked"> 已确认地图上的位置、朝向与现场一致</label>
<div class="toolbar" style="margin-top:14px"><button data-chassis="goto" id="chassisGoto">前往所选点位</button><button data-chassis="pause" class="secondary">暂停</button><button data-chassis="resume" class="secondary">继续</button></div>
<div class="toolbar" style="margin-top:10px"><button data-chassis="stop" class="stop">停止前往点位</button><button data-chassis="stop_nav" class="stop">关闭导航</button></div>
<div id="chassisMessage" class="hint" role="status">底盘负责执行导航，操作后请核对反馈。</div>
</div></div></details></section>
<script>
(()=>{
const el=id=>document.getElementById('chassis'+id);
let logged=false,busy=false,state=null,lastState=0,selectedMap=null,selectedPoint=null,points=[],view=null,mapImage=null,mapSequence=0,mapsLoaded=false;
const buttons=[...document.querySelectorAll('[data-chassis]')];
function message(text,bad=false){el('Message').textContent=text;el('Message').style.color=bad?'#b3261e':'#6e6e73';}
async function api(path,data){const limit=path.startsWith('map/')?60000:18000;let timer;const request=(async()=>{const r=await fetch('/api/chassis/'+path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.message||d.error||'底盘接口请求失败');return d;})();try{return await Promise.race([request,new Promise((resolve,reject)=>{timer=setTimeout(()=>reject(Error(path==='command'?'操作超时，执行结果尚未确认，请先核对底盘状态':'请求超时，请检查底盘连接后重试')),limit);})]);}finally{clearTimeout(timer);}}
function controls(){const fresh=logged&&state&&Date.now()-lastState<10000;const nav=!!state?.running;const match=nav&&Number(state?.map_id)===selectedMap;const emergency=state?.estop?.active||!state?.estop?.available;
for(const b of buttons){const cmd=b.dataset.chassis;const stop=cmd==='stop'||cmd==='stop_nav';b.disabled=stop?!logged:(!fresh||busy||((cmd==='start'||cmd==='goto'||cmd==='resume'||cmd==='posture')&&emergency)||(cmd==='start'&&(!selectedMap||nav))||(cmd==='posture'&&nav)||(cmd==='goto'&&(!match||!state?.pose||!selectedPoint||!el('LocationChecked').checked))||((cmd==='pause'||cmd==='resume')&&!nav));}}
function position(p){if(!view||!p||!Number.isFinite(Number(p.x))||!Number.isFinite(Number(p.y)))return null;const x=view.left+(Number(p.x)-view.min_x)*view.scale,y=view.top+(view.max_y-Number(p.y))*view.scale;return x>=0&&x<=1000&&y>=0&&y<=1000?{x,y}:null;}
function draw(){const c=el('Canvas').getContext('2d');c.clearRect(0,0,1000,1000);if(!mapImage)return;c.drawImage(mapImage,0,0,1000,1000);if(!view)return;
points.forEach((p,i)=>{const xy=position(p.point);if(!xy)return;c.beginPath();c.arc(xy.x,xy.y,p.id===selectedPoint?10:6,0,Math.PI*2);c.fillStyle=p.id===selectedPoint?'#0071e3':'#e78020';c.fill();c.font='16px sans-serif';c.fillStyle='#252525';c.fillText(String(i+1),xy.x+10,xy.y-9);});
const xy=position(Number(state?.map_id)===selectedMap?state?.pose:null);if(xy){c.fillStyle='#269354';c.beginPath();c.arc(xy.x,xy.y,8,0,Math.PI*2);c.fill();const yaw=Number(state.pose.yaw);if(Number.isFinite(yaw)){c.strokeStyle='#269354';c.lineWidth=4;c.beginPath();c.moveTo(xy.x,xy.y);c.lineTo(xy.x+24*Math.cos(yaw),xy.y-24*Math.sin(yaw));c.stroke();}}}
function selectPoint(id){selectedPoint=id;const chosen=points.find(p=>p.id===id);document.dispatchEvent?.(new CustomEvent('chassis-selection',{detail:{map_id:selectedMap,waypoint_id:id,name:chosen?.name}}));document.querySelectorAll('.chassis-point').forEach(b=>b.classList.toggle('selected',Number(b.dataset.id)===id));draw();controls();}
async function loadMap(){const seq=++mapSequence;selectedMap=Number(el('Maps').value)||null;selectedPoint=null;points=[];view=null;mapImage=null;el('LocationChecked').checked=false;el('Canvas').style.display='none';el('MapHint').style.display='block';el('MapHint').textContent='正在加载地图…';el('Points').replaceChildren();controls();if(!selectedMap){el('MapHint').textContent='请选择地图';return;}
try{const d=await api('map/'+selectedMap);if(seq!==mapSequence)return;points=d.waypoints||[];view=d.view;for(const [i,p] of points.entries()){const b=document.createElement('button');b.className='chassis-point';b.dataset.id=p.id;const pos=p.point||{};b.textContent=`${i+1}. ${p.name||('点位 '+p.id)} · ${Number(pos.x||0).toFixed(2)}, ${Number(pos.y||0).toFixed(2)} m`;b.disabled=p.is_active===false;b.onclick=()=>selectPoint(p.id);el('Points').append(b);}const r=await fetch(d.image);if(!r.ok)throw Error('地图图像读取失败');const blob=await r.blob();const url=URL.createObjectURL(blob);const img=new Image();img.onload=()=>{URL.revokeObjectURL(url);if(seq!==mapSequence)return;mapImage=img;el('Canvas').style.display='block';el('MapHint').style.display='none';draw();};img.onerror=()=>{URL.revokeObjectURL(url);message('地图图像无法显示',true);};img.src=url;el('MapCaption').textContent=(view?.source||'底盘 2D 地图')+' · 橙色：点位，蓝色：所选点位，绿色：位置反馈（有数据时）。';if(points.length)selectPoint(points[0].id);message('地图已加载，请确认定位后再前往点位。');}catch(e){if(seq!==mapSequence)return;el('MapHint').textContent=e.message;message(e.message,true);}}
async function maps(){const d=await api('maps');mapsLoaded=true;const previous=el('Maps').value;el('Maps').replaceChildren();for(const m of d.maps||[]){const o=document.createElement('option');o.value=m.id;o.textContent=m.name||('地图 '+m.id);el('Maps').append(o);}if([...el('Maps').options].some(o=>o.value===previous))el('Maps').value=previous;await loadMap();}
async function poll(){try{const d=await api('state');logged=true;if(!mapsLoaded){mapsLoaded=true;maps().catch(e=>message(e.message,true));}state={...d.state,pose:d.pose};lastState=Date.now();el('Connection').textContent='底盘已连接';el('Connection').className='status ok';const names=[...el('Maps').options];const active=names.find(o=>Number(o.value)===Number(state.map_id));const serial=state.nav_serial||{};el('NavState').textContent=(state.running?'导航运行中 · '+(active?.textContent||state.map_id):'导航未启动')+(serial.active?'\n目标 ID：'+serial.target_id+(serial.arrived?' · 已到达':' · 执行中'):'')+(state.estop?.active?'\n急停已触发':'');const p=d.pose;el('Pose').textContent=p&&Number.isFinite(Number(p.x))&&Number.isFinite(Number(p.y))?`位置：X ${Number(p.x).toFixed(2)}，Y ${Number(p.y).toFixed(2)} m；朝向 ${Number(p.yaw||0).toFixed(2)} rad`:'暂无位置反馈；请先启动地图导航并完成定位。';draw();}catch(e){state=null;lastState=0;if(!busy){el('Connection').textContent=e.message;el('Connection').className='status bad';}el('Pose').textContent='位置反馈不可用';draw();}controls();setTimeout(poll,3000);}
const loginStorageKey='agx.chassis.login.v1';
function rememberedLogin(){try{const v=JSON.parse(localStorage.getItem(loginStorageKey)||'null');return v&&typeof v.username==='string'&&typeof v.password==='string'&&v.password?v:null;}catch{return null;}}
el('ForgetLogin').onclick=()=>{try{localStorage.removeItem(loginStorageKey);}catch{}el('Password').value='';el('Password').placeholder='底盘密码';message('已清除此浏览器保存的登录信息');};
el('Connect').onclick=async()=>{if(busy)return;busy=true;el('Connect').disabled=true;el('Connect').textContent='正在连接…';el('Connection').textContent='正在登录底盘…';el('Connection').className='status';message('正在登录底盘，请稍候…');controls();try{const username=el('User').value.trim(),saved=rememberedLogin(),password=el('Password').value||(saved?.username===username?saved.password:'');if(!password)throw Error('请输入底盘密码');await api('login',{username,password});try{localStorage.setItem(loginStorageKey,JSON.stringify({username,password}));el('Password').placeholder='已记住，无需重复输入';}catch{}el('Password').value='';logged=true;el('Connection').textContent='登录成功';el('Connection').className='status ok';message('底盘已连接，正在读取地图。');mapsLoaded=true;await maps();}catch(e){el('Connection').textContent=e.message;el('Connection').className='status bad';message(e.message,true);}finally{busy=false;el('Connect').disabled=false;el('Connect').textContent='连接底盘';controls();}};
['User','Password'].forEach(id=>{el(id).onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();return el('Connect').onclick();}};});
el('Maps').onchange=loadMap;el('Refresh').onclick=()=>maps().catch(e=>message(e.message,true));el('LocationChecked').onchange=controls;
buttons.forEach(b=>b.onclick=async()=>{const cmd=b.dataset.chassis;const stop=cmd==='stop'||cmd==='stop_nav';if(!stop){busy=true;controls();}try{const d=await api('command',{cmd,map_id:selectedMap,waypoint_id:selectedPoint,posture:b.dataset.posture});if(cmd==='start')el('LocationChecked').checked=false;message(d.message);}catch(e){message(e.message,true);}finally{if(!stop)busy=false;controls();}});
controls();const saved=rememberedLogin();if(saved){el('User').value=saved.username;el('Password').placeholder='已记住，无需重复输入';el('Connect').onclick();}poll();
})();
</script>
'''
