"""Read-only map position and URDF arm viewer for the mobile operations page."""

ROBOT_LIVE_HTML = r'''
<style>
.robot-live{margin-top:14px;padding:14px;border:1px solid #e5e5ea;border-radius:12px;background:#fbfbfd}
.robot-live-heading{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:10px}
.robot-live-heading h3{margin:0;font-size:14px}.robot-live-heading small{color:#6e6e73;font-size:11px}
.robot-live-grid{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:12px}
.robot-live-pane{min-width:0}.robot-live-title{display:flex;align-items:center;gap:7px;font-size:12px;font-weight:600;margin-bottom:8px}
.robot-live-dot{width:7px;height:7px;border-radius:50%;background:#86868b}.robot-live-dot.online{background:#22a06b}
.robot-live-stage{height:320px;position:relative;border:1px solid #e5e5ea;border-radius:10px;overflow:hidden;background:#f5f5f7}
.robot-live-stage canvas{display:block;width:100%;height:100%;position:absolute;inset:0;touch-action:none}
.robot-live-meta{min-height:34px;font:11px/1.55 ui-monospace,Consolas,monospace;color:#6e6e73;overflow-wrap:anywhere;margin-top:7px}
.robot-live-actions{display:flex;flex-wrap:wrap;gap:6px;margin-top:7px}.robot-live-actions button{min-height:28px;padding:4px 8px;font-size:11px}
.robot-live-note{font-size:11px;color:#6e6e73;margin-top:8px;line-height:1.5}
@media(max-width:650px){.robot-live-grid{grid-template-columns:1fr}.robot-live-stage{height:280px}.robot-live-heading{align-items:flex-start;flex-wrap:wrap}}
</style>
<div class="robot-live" id="robotLivePanel">
 <div class="robot-live-heading"><h3>实时地图与机械臂姿态</h3><small>位置与关节反馈实时更新</small></div>
 <div class="robot-live-grid">
  <div class="robot-live-pane">
   <div class="robot-live-title"><span class="robot-live-dot" id="robotLiveMapDot"></span><span id="robotLiveMapTitle">机器狗 · 当前地图</span></div>
   <div class="robot-live-stage"><canvas id="robotLiveMap" aria-label="机器狗在当前地图中的实时位置与朝向"></canvas></div>
   <div class="robot-live-meta" id="robotLiveMapMeta" role="status">等待底盘连接与地图</div>
   <div class="robot-live-actions"><button type="button" class="secondary" id="robotLiveFit">全图</button><button type="button" class="secondary" id="robotLiveFollow">跟随机器狗</button><button type="button" class="secondary" id="robotLiveZoomIn" aria-label="放大地图">＋</button><button type="button" class="secondary" id="robotLiveZoomOut" aria-label="缩小地图">−</button><button type="button" class="secondary" id="robotLiveReload">重载地图</button></div>
   <div class="robot-live-note">蓝色机器狗标记及箭头表示位置、朝向；橙点为工作点。拖动平移，滚轮缩放。标记尺寸为示意。</div>
  </div>
  <div class="robot-live-pane">
   <div class="robot-live-title"><span class="robot-live-dot" id="robotLiveArmDot"></span>机械臂 · 实时三维姿态</div>
   <div class="robot-live-stage"><canvas id="robotLiveMesh" aria-hidden="true"></canvas><canvas id="robotLiveArm" aria-label="根据真实关节反馈更新的机械臂三维模型"></canvas></div>
   <div class="robot-live-meta" id="robotLiveArmMeta" role="status">等待机械臂反馈</div>
   <div class="robot-live-actions"><button type="button" class="secondary" id="robotLiveResetArm">重置视角</button><button type="button" class="secondary" id="robotLiveClearTrace">清除末端轨迹</button><button type="button" class="secondary" id="robotLiveReloadArm">重载模型</button></div>
   <div class="robot-live-note" id="robotLiveModelNote">拖动旋转，滚轮缩放；橙线为关节7末端轨迹。机械臂以自身基座坐标显示。</div>
  </div>
 </div>
</div>
<script>
(()=>{
'use strict';
// Coordinate and validity helpers stay independent of rendering.
function validNumber(v){return typeof v==='number'&&Number.isFinite(v);}
function validVector(v){return Array.isArray(v)&&v.length===3&&v.every(validNumber);}
function mapPixel(p,v){if(!p||!v||![p.x,p.y,v.left,v.top,v.min_x,v.max_y,v.scale].every(validNumber)||v.scale<=0)return null;return [v.left+(p.x-v.min_x)*v.scale,v.top+(v.max_y-p.y)*v.scale];}
function mapView(data){if(data.view?.scale>0)return data.view;const info=data.map?.map_2d_info,r=info?.resolution,o=info?.origin_pixel,sz=info?.image_size;if(!validNumber(r)||r<=0||!Array.isArray(o)||o.length!==2||!o.every(validNumber)||!Array.isArray(sz)||sz.length!==2||!sz.every(v=>validNumber(v)&&v>0))return null;return {left:o[0],top:o[1],min_x:0,max_y:0,scale:1/r,width:sz[0],height:sz[1],source:'2D 栅格地图'};}
function poseUsable(s,id,at,now){const p=s?.pose;return Boolean(s?.connected&&s?.state?.running&&Number(s.state.map_id)===id&&s.localization?.valid===true&&p&&[p.x,p.y,p.yaw,p.time].every(validNumber)&&Math.abs(now/1000-p.time)<5&&now-at<4000);}
function armUsable(s,at,now){return Boolean(s?.telemetry?.fresh&&now-at<1500&&Array.isArray(s.segments)&&s.segments.some(x=>validVector(x.a)&&validVector(x.b)));}
function multiply(a,b){return a.map(row=>b[0].map((_,j)=>row.reduce((sum,v,k)=>sum+v*b[k][j],0)));}
function columnMatrix(m){return new Float32Array(m[0].flatMap((_,j)=>m.map(row=>row[j])));}
const el=id=>document.getElementById('robotLive'+id);
const mapCanvas=el('Map'),mc=mapCanvas.getContext('2d'),armCanvas=el('Arm'),ac=armCanvas.getContext('2d'),meshCanvas=el('Mesh');
let chassis=null,chassisAt=0,arm=null,armAt=0,closed=false;
const map={id:null,requestId:null,image:null,view:null,points:[],name:'',seq:0,zoom:1,cx:500,cy:500,follow:false,drag:null,error:'',loading:false};
let yaw=.7,pitch=.4,armZoom=1,armDrag=null,trace=[],meshItems=[],meshProgram=null,modelMessage='模型加载中',modelSeq=0;
let gl=meshCanvas.getContext('webgl');
async function get(path,timeout=6500){const c=new AbortController(),timer=setTimeout(()=>c.abort(),timeout);try{const r=await fetch(path,{cache:'no-store',signal:c.signal});if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();if(d.ok===false)throw Error(d.message||d.error||'读取失败');return d;}finally{clearTimeout(timer);}}
function size(canvas){const r=canvas.getBoundingClientRect(),d=Math.min(window.devicePixelRatio||1,2),w=Math.max(1,r.width),h=Math.max(1,r.height);if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){canvas.width=Math.round(w*d);canvas.height=Math.round(h*d);}return {w,h,d};}
function empty(ctx,w,h,text){ctx.fillStyle='#6e6e73';ctx.font='12px sans-serif';ctx.textAlign='center';ctx.fillText(text,w/2,h/2);ctx.textAlign='left';}
function drawMap(){const {w,h,d}=size(mapCanvas);mc.setTransform(d,0,0,d,0,0);mc.clearRect(0,0,w,h);const live=poseUsable(chassis,map.id,chassisAt,Date.now());el('MapDot').classList.toggle('online',live);
if(!map.image){empty(mc,w,h,map.loading?'正在加载地图…':map.error||'连接底盘后显示当前地图');return;}
const scale=Math.min(w/map.image.width,h/map.image.height)*map.zoom;const xy=live?mapPixel(chassis.pose,map.view):null;
if(map.follow&&xy){map.cx=xy[0];map.cy=xy[1];}
const screen=p=>[w/2+(p[0]-map.cx)*scale,h/2+(p[1]-map.cy)*scale];
mc.drawImage(map.image,w/2-map.cx*scale,h/2-map.cy*scale,map.image.width*scale,map.image.height*scale);
for(const p of map.points){const q=mapPixel(p.point,map.view);if(!q)continue;const [x,y]=screen(q);mc.fillStyle='#e78020';mc.beginPath();mc.arc(x,y,4,0,Math.PI*2);mc.fill();if(map.zoom>1.3){mc.font='11px sans-serif';mc.fillStyle='#424245';mc.fillText(p.name||String(p.id),x+7,y-6);}}
if(xy){const [x,y]=screen(xy);mc.save();mc.translate(x,y);mc.rotate(-chassis.pose.yaw);mc.shadowColor='rgba(0,122,255,.25)';mc.shadowBlur=8;mc.fillStyle='#007aff';mc.strokeStyle='#fff';mc.lineWidth=2;mc.beginPath();mc.roundRect(-12,-8,24,16,4);mc.fill();mc.stroke();mc.shadowBlur=0;mc.beginPath();mc.moveTo(24,0);mc.lineTo(13,-6);mc.lineTo(13,6);mc.closePath();mc.fill();mc.restore();mc.font='11px sans-serif';mc.fillStyle='#0055af';mc.fillText('机器狗',x+14,y+22);}
}
function activeMap(){if(chassis?.connected&&chassis.state?.running&&Number(chassis.state.map_id)>0)return Number(chassis.state.map_id);return Number(document.getElementById('map')?.value)||null;}
function mapStatus(){const live=poseUsable(chassis,map.id,chassisAt,Date.now());const current=chassis?.connected&&chassis.state?.running;el('MapTitle').textContent='机器狗 · '+(map.name||'地图')+(map.id?' (ID '+map.id+')':'')+(current?'':' · 预览');
let text;if(!chassis?.connected)text='请先连接底盘';else if(!map.id)text='请选择地图，或启动地图定位';else if(map.loading)text='正在加载地图…';else if(map.error)text=map.error;else if(!map.view)text='地图缺少坐标比例，无法叠加位置';else if(live){const p=chassis.pose;text=`X ${p.x.toFixed(2)} m · Y ${p.y.toFixed(2)} m · 朝向 ${(p.yaw*180/Math.PI).toFixed(1)}° · ${Math.max(0,Date.now()/1000-p.time).toFixed(1)} 秒前`;if(!mapPixel(p,map.view))text+=' · 坐标无法投影';}else text=current?(chassis.localization?.reason||'定位反馈过期或无效，实时标记已隐藏'):'地图定位未启动，显示工作点预览';el('MapMeta').textContent=text;
el('Follow').disabled=!live||!map.view;el('Fit').disabled=el('ZoomIn').disabled=el('ZoomOut').disabled=!map.image;
}
async function loadMap(id,force=false){if(!id){map.seq++;map.requestId=map.id=null;map.image=map.view=null;map.loading=false;map.error='';drawMap();mapStatus();return;}if(!force&&map.requestId===id)return;
const seq=++map.seq;map.requestId=id;map.id=id;map.image=map.view=null;map.points=[];map.name='地图';map.error='';map.loading=true;map.zoom=1;map.cx=map.cy=500;map.follow=false;drawMap();mapStatus();
try{const d=await get('/api/chassis/map/'+id,65000);if(seq!==map.seq)return;
const response=await fetch(d.image,{cache:'no-store'});if(!response.ok)throw Error('地图图像读取失败');const blob=await response.blob();const url=URL.createObjectURL(blob);let image;try{image=await new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=()=>reject(Error('地图图像无法显示'));img.src=url;});}finally{URL.revokeObjectURL(url);}if(seq!==map.seq)return;
map.image=image;map.view=mapView(d);if(map.view&&(map.view.width&&map.view.width!==image.width||map.view.height&&map.view.height!==image.height))map.view=null;map.points=d.waypoints||[];map.name=d.map?.name||'地图';map.cx=image.width/2;map.cy=image.height/2;const focus=map.points.filter(p=>p.is_active!==false).map(p=>mapPixel(p.point,map.view)).filter(Boolean);if(focus.length){const xs=focus.map(p=>p[0]),ys=focus.map(p=>p[1]),loX=Math.min(...xs),hiX=Math.max(...xs),loY=Math.min(...ys),hiY=Math.max(...ys),padding=Math.max(24,map.view.scale*2),{w,h}=size(mapCanvas),fit=Math.min(w/image.width,h/image.height);map.cx=(loX+hiX)/2;map.cy=(loY+hiY)/2;map.zoom=Math.max(1,Math.min(20,Math.min(w/(hiX-loX+2*padding),h/(hiY-loY+2*padding))/fit));}
}catch(e){if(seq!==map.seq)return;map.error='地图读取失败：'+e.message;}finally{if(seq===map.seq){map.loading=false;drawMap();mapStatus();}}}
function setZoom(value,anchor){const {w,h}=size(mapCanvas);if(!map.image)return;const before=Math.min(w/map.image.width,h/map.image.height)*map.zoom;const next=Math.max(1,Math.min(40,value));if(anchor){map.cx+=(anchor[0]-w/2)/before-(anchor[0]-w/2)/(before*next/map.zoom);map.cy+=(anchor[1]-h/2)/before-(anchor[1]-h/2)/(before*next/map.zoom);}map.zoom=next;map.follow=false;drawMap();}
el('Fit').onclick=()=>{if(!map.image)return;map.zoom=1;map.cx=map.image.width/2;map.cy=map.image.height/2;map.follow=false;drawMap();};
el('Follow').onclick=()=>{if(!map.view||!poseUsable(chassis,map.id,chassisAt,Date.now()))return;map.zoom=Math.max(1,Math.min(40,map.image.width/(map.view.scale*8)));map.follow=true;drawMap();};
el('ZoomIn').onclick=()=>setZoom(map.zoom*1.5);el('ZoomOut').onclick=()=>setZoom(map.zoom/1.5);el('Reload').onclick=()=>loadMap(activeMap(),true);
mapCanvas.onpointerdown=e=>{if(e.button!==0||!map.image)return;map.drag=[e.clientX,e.clientY];map.follow=false;mapCanvas.setPointerCapture(e.pointerId);};mapCanvas.onpointermove=e=>{if(!map.drag)return;const {w,h}=size(mapCanvas),s=Math.min(w/map.image.width,h/map.image.height)*map.zoom;map.cx-=(e.clientX-map.drag[0])/s;map.cy-=(e.clientY-map.drag[1])/s;map.drag=[e.clientX,e.clientY];drawMap();};mapCanvas.onpointerup=mapCanvas.onpointercancel=mapCanvas.onlostpointercapture=()=>map.drag=null;
mapCanvas.addEventListener('wheel',e=>{e.preventDefault();const r=mapCanvas.getBoundingClientRect();setZoom(map.zoom*Math.exp(-e.deltaY*.001),[e.clientX-r.left,e.clientY-r.top]);},{passive:false});
document.getElementById('map')?.addEventListener('change',()=>loadMap(activeMap()));
function shader(type,text){const s=gl.createShader(type);gl.shaderSource(s,text);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s;}
async function loadModel(){const seq=++modelSeq;if(gl&&!gl.isContextLost()){for(const item of meshItems)gl.deleteBuffer(item.buffer);if(meshProgram)gl.deleteProgram(meshProgram);}meshProgram=null;meshItems=[];modelMessage='模型加载中';try{if(!gl||gl.isContextLost())throw Error('WebGL 不可用');const program=gl.createProgram();gl.attachShader(program,shader(gl.VERTEX_SHADER,'attribute vec3 position; attribute vec3 normal; attribute vec3 color; uniform mat4 model; uniform mat4 camera; varying vec3 n; varying vec3 c; void main(){gl_Position=camera*model*vec4(position,1.0);n=mat3(model)*normal;c=color;}'));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,'precision mediump float; varying vec3 n; varying vec3 c; void main(){float light=0.35+0.65*abs(dot(normalize(n),normalize(vec3(0.4,-0.6,0.8))));gl_FragColor=vec4((vec3(0.10)+sqrt(max(c,vec3(0.0)))*0.8)*light,1.0);}'));gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));meshProgram=program;
const manifest=await get('/api/arm/model');if(manifest.error)throw Error(manifest.error);const loaded=[];for(let i=0;i<manifest.visuals.length;i+=2){const batch=await Promise.all(manifest.visuals.slice(i,i+2).map(async item=>{const response=await fetch('/api/arm/mesh/'+encodeURIComponent(item.id));if(!response.ok)throw Error('网格读取失败');const bytes=await response.arrayBuffer();if(seq!==modelSeq)return null;const buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(bytes),gl.STATIC_DRAW);return {...item,buffer};}));if(seq!==modelSeq)return;loaded.push(...batch);modelMessage='模型加载 '+loaded.length+'/'+manifest.visuals.length;}
meshItems=loaded;modelMessage='URDF 实体模型 · '+loaded.length+' 个网格';
}catch(e){if(seq===modelSeq)modelMessage='关节骨架显示 · '+e.message;}drawArm();}
function project(p,w,h){const x=p[0]*Math.cos(yaw)-p[1]*Math.sin(yaw),y=p[0]*Math.sin(yaw)+p[1]*Math.cos(yaw),s=Math.min(w,h)*.82*armZoom;return [w/2+x*s,h*.78-(p[2]*Math.cos(pitch)-y*Math.sin(pitch))*s];}
function armLine(a,b,color,width,w,h){const u=project(a,w,h),v=project(b,w,h);ac.strokeStyle=color;ac.lineWidth=width;ac.lineCap='round';ac.beginPath();ac.moveTo(...u);ac.lineTo(...v);ac.stroke();}
function drawArm(){const {w,h,d}=size(armCanvas);size(meshCanvas);ac.setTransform(d,0,0,d,0,0);ac.clearRect(0,0,w,h);const live=armUsable(arm,armAt,Date.now());el('ArmDot').classList.toggle('online',live);
if(gl&&!gl.isContextLost()){gl.viewport(0,0,meshCanvas.width,meshCanvas.height);gl.clearColor(.961,.961,.969,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);if(live&&meshProgram&&meshItems.length){gl.enable(gl.DEPTH_TEST);gl.useProgram(meshProgram);const cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch),s=Math.min(w,h)*.82*armZoom;const camera=[[cy*s*2/w,-sy*s*2/w,0,0],[-sy*sp*s*2/h,-cy*sp*s*2/h,cp*s*2/h,-.56],[-sy*cp/4,-cy*cp/4,-sp/4,0],[0,0,0,1]];gl.uniformMatrix4fv(gl.getUniformLocation(meshProgram,'camera'),false,columnMatrix(camera));for(const item of meshItems){const t=arm.transforms?.[item.link];if(!t)continue;gl.uniformMatrix4fv(gl.getUniformLocation(meshProgram,'model'),false,columnMatrix(multiply(t,item.matrix)));gl.bindBuffer(gl.ARRAY_BUFFER,item.buffer);['position','normal','color'].forEach((name,i)=>{const a=gl.getAttribLocation(meshProgram,name);gl.enableVertexAttribArray(a);gl.vertexAttribPointer(a,3,gl.FLOAT,false,36,i*12);});gl.drawArrays(gl.TRIANGLES,0,item.vertices);}}}
if(!live){empty(ac,w,h,arm?'机械臂反馈过期，等待恢复':'等待机械臂实时反馈');el('ArmMeta').textContent='机械臂反馈不可用，实时姿态已隐藏';return;}
for(let x=-.5;x<=.51;x+=.1){armLine([x,-.5,0],[x,.5,0],'#e1e3e8',1,w,h);armLine([-.5,x,0],[.5,x,0],'#e1e3e8',1,w,h);}
armLine([0,0,0],[.18,0,0],'#ef6464',2,w,h);armLine([0,0,0],[0,.18,0],'#22a06b',2,w,h);armLine([0,0,0],[0,0,.18],'#007aff',2,w,h);
if(!meshItems.length||!gl||gl.isContextLost())for(const segment of arm.segments){if(!validVector(segment.a)||!validVector(segment.b))continue;armLine(segment.a,segment.b,'#647c97',7,w,h);const p=project(segment.b,w,h);ac.fillStyle='#007aff';ac.beginPath();ac.arc(...p,4,0,Math.PI*2);ac.fill();}
for(let i=1;i<trace.length;i++)armLine(trace[i-1],trace[i],'#de9100',2,w,h);
ac.fillStyle='#6e6e73';ac.font='11px sans-serif';ac.fillText('基座坐标 · 单位 m',12,20);
const joints=arm.telemetry?.joints||{};el('ArmMeta').textContent=Array.from({length:7},(_,i)=>{const v=joints['joint'+(i+1)];return 'J'+(i+1)+' '+(validNumber(v)?(v*180/Math.PI).toFixed(1)+'°':'—');}).join(' · ')+(arm.telemetry?.error?' · 故障码 '+arm.telemetry.error:'');el('ModelNote').textContent=modelMessage+' · 拖动旋转，滚轮缩放；橙线为关节7末端轨迹。';}
armCanvas.onpointerdown=e=>{if(e.button!==0)return;armDrag=[e.clientX,e.clientY];armCanvas.setPointerCapture(e.pointerId);};armCanvas.onpointermove=e=>{if(!armDrag)return;yaw+=(e.clientX-armDrag[0])*.01;pitch=Math.max(-1.4,Math.min(1.4,pitch+(e.clientY-armDrag[1])*.01));armDrag=[e.clientX,e.clientY];drawArm();};armCanvas.onpointerup=armCanvas.onpointercancel=armCanvas.onlostpointercapture=()=>armDrag=null;
armCanvas.addEventListener('wheel',e=>{e.preventDefault();armZoom=Math.max(.3,Math.min(4,armZoom*Math.exp(-e.deltaY*.001)));drawArm();},{passive:false});el('ResetArm').onclick=()=>{yaw=.7;pitch=.4;armZoom=1;drawArm();};el('ClearTrace').onclick=()=>{trace=[];drawArm();};el('ReloadArm').onclick=loadModel;
meshCanvas.addEventListener('webglcontextlost',e=>{e.preventDefault();meshItems=[];modelMessage='WebGL 中断，关节骨架显示';drawArm();});meshCanvas.addEventListener('webglcontextrestored',loadModel);
let chassisBusy=false,armBusy=false;
async function pollChassis(){if(closed||document.hidden||chassisBusy)return;chassisBusy=true;try{chassis=await get('/api/chassis/state');chassisAt=Date.now();loadMap(activeMap());}catch(e){chassis=null;el('MapMeta').textContent='底盘状态不可用：'+e.message;}finally{chassisBusy=false;drawMap();mapStatus();}}
async function pollArm(){if(closed||document.hidden||armBusy)return;armBusy=true;try{arm=await get('/api/arm/status',4000);armAt=Date.now();if(armUsable(arm,armAt,Date.now())){const end=arm.segments.find(s=>s.name==='joint7')?.b;if(validVector(end)&&(!trace.length||Math.hypot(...end.map((v,i)=>v-trace.at(-1)[i]))>.002)){trace.push(end.slice());if(trace.length>200)trace.shift();}}else trace=[];}catch(e){arm=null;trace=[];}finally{armBusy=false;drawArm();}}
const resize=new ResizeObserver(()=>{drawMap();drawArm();});resize.observe(mapCanvas.parentElement);resize.observe(armCanvas.parentElement);
const startTimers=()=>[setInterval(pollChassis,1000),setInterval(pollArm,500),setInterval(()=>{drawMap();mapStatus();drawArm();},500)];let timers=startTimers();
window.addEventListener('pagehide',()=>{closed=true;timers.forEach(clearInterval);resize.disconnect();});document.addEventListener('visibilitychange',()=>{if(!document.hidden){pollChassis();pollArm();}else{chassisAt=armAt=0;drawMap();drawArm();}});
window.addEventListener('pageshow',()=>{if(closed){closed=false;resize.observe(mapCanvas.parentElement);resize.observe(armCanvas.parentElement);timers=startTimers();pollChassis();pollArm();}});loadModel();pollChassis();pollArm();
})();
</script>
'''
