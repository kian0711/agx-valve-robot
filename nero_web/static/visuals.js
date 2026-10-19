import * as THREE from '/vendor/three.module.js';
import {OrbitControls} from '/vendor/OrbitControls.js';
import {STLLoader} from '/vendor/STLLoader.js';

const $=id=>document.getElementById(id);
const viewport=$('robot-view');
let latestState=null, mediaState=null, modelVersion=-1, trajectoryVersion=-1;
let live=null, ghost=null, trajectory=null, trace=null, playing=false, elapsed=0;
let scene, camera, renderer, orbit, busy=false, frameBusy=false, frameId=-1, imageURL=null;
const geometries=new Map();
const liveMaterial=new THREE.MeshStandardMaterial({color:0xbac8cd,roughness:.48,metalness:.25});
const ghostMaterial=new THREE.MeshStandardMaterial({color:0xffb96d,transparent:true,opacity:.34,depthWrite:false,roughness:.6});

function origin(group,xyz,rpy){
  group.position.fromArray(xyz);
  group.quaternion.setFromEuler(new THREE.Euler(rpy[0],rpy[1],rpy[2],'ZYX'));
}
function graph(model,material){
  const root=new THREE.Group(), links=new Map(), joints=[];
  for(const link of model.links){
    const group=new THREE.Group(); links.set(link.name,group);
    for(const v of link.visuals){
      let geometry;
      if(v.kind==='mesh')geometry=geometries.get(v.url);
      else if(v.kind==='box')geometry=new THREE.BoxGeometry(...v.size);
      else if(v.kind==='sphere')geometry=new THREE.SphereGeometry(v.radius,16,12);
      else if(v.kind==='cylinder'){geometry=new THREE.CylinderGeometry(v.radius,v.radius,v.length,20);geometry.rotateX(Math.PI/2);}
      if(!geometry)continue;
      const mesh=new THREE.Mesh(geometry,material);origin(mesh,v.xyz,v.rpy);
      if(v.scale)mesh.scale.fromArray(v.scale);group.add(mesh);
    }
  }
  const children=new Set();
  for(const j of model.joints){
    const fixed=new THREE.Group(), moving=new THREE.Group();
    origin(fixed,j.xyz,j.rpy);fixed.add(moving);moving.add(links.get(j.child));links.get(j.parent).add(fixed);
    children.add(j.child);joints.push({...j,node:moving});
  }
  for(const [name,link] of links)if(!children.has(name))root.add(link);
  const axes=[];
  for(const name of ['base_link','tcp_link','gripper_base']){
    const link=links.get(name);if(link){const helper=new THREE.AxesHelper(.09);link.add(helper);axes.push(helper);}
  }
  scene.add(root);return {root,links,joints,axes};
}
function pose(robot,positions){
  if(!robot)return;
  for(const j of robot.joints){
    let value=positions[j.name]||0;
    if(j.mimic)value=(positions[j.mimic.joint]||0)*j.mimic.multiplier+j.mimic.offset;
    const axis=new THREE.Vector3(...j.axis).normalize();
    if(j.type==='revolute'||j.type==='continuous')j.node.quaternion.setFromAxisAngle(axis,value);
    if(j.type==='prismatic')j.node.position.copy(axis.multiplyScalar(value));
  }
  robot.root.updateMatrixWorld(true);
}
async function loadModel(model){
  $('model-status').textContent='加载机器人几何…';
  const session=window.neroConsole.session();
  const loader=new STLLoader();loader.setRequestHeader({'X-Control-Token':session.token,'X-Client-ID':session.client});
  const urls=[...new Set(model.links.flatMap(l=>l.visuals.filter(v=>v.url).map(v=>v.url)))];
  let missing=0;
  await Promise.all(urls.map(async url=>{
    if(geometries.has(url))return;
    try{const geometry=await loader.loadAsync(url);geometry.computeVertexNormals();geometries.set(url,geometry);}
    catch{missing++;}
  }));
  if(live)scene.remove(live.root);if(ghost)scene.remove(ghost.root);
  live=graph(model,liveMaterial);ghost=graph(model,ghostMaterial);ghost.root.visible=false;
  ghost.axes.forEach(a=>a.visible=false);updateLive();
  $('model-status').textContent=model.source+(missing||model.missing_meshes?' · 部分网格缺失':'');
  if(trajectory)drawTrajectory();
}
function updateLive(){
  if(!live)return;
  const state=latestState||{};
  const q={...(state.joints||{})};
  if(state.gripper?.width_mm!==undefined)q.gripper=state.gripper.width_mm/1000;
  pose(live,q);
  live.axes.forEach(a=>a.visible=$('show-axes').checked);
  $('view-label').textContent=state.mode==='demo'?'离线演示 · 模型参考姿态':state.fresh?'真实关节反馈':'参考模型 / 反馈已过期';
}
function pointState(point){
  const q={...(trajectory.start||{})};
  trajectory.names.forEach((name,i)=>q[name]=point.q[i]);
  return q;
}
function drawTrajectory(){
  if(trace){scene.remove(trace);trace.geometry.dispose();trace=null;}
  if(!ghost||!trajectory?.points?.length){if(ghost)ghost.root.visible=false;return;}
  const vertices=[];
  for(const point of trajectory.points){
    pose(ghost,pointState(point));
    const tip=ghost.links.get('tcp_link')||ghost.links.get('link7');
    if(tip)vertices.push(tip.getWorldPosition(new THREE.Vector3()));
  }
  if(vertices.length>1){trace=new THREE.Line(new THREE.BufferGeometry().setFromPoints(vertices),new THREE.LineBasicMaterial({color:0xffba70}));scene.add(trace);}
  ghost.root.visible=true;elapsed=0;setProgress(0);
}
function duration(){return trajectory?.points?.at(-1)?.t||0;}
function setProgress(seconds){
  if(!trajectory?.points?.length||!ghost)return;
  const points=trajectory.points;
  let i=points.findIndex(p=>p.t>=seconds);if(i<0)i=points.length-1;
  const b=points[i],a=points[Math.max(0,i-1)];
  const fraction=b.t>a.t?Math.max(0,Math.min(1,(seconds-a.t)/(b.t-a.t))):0;
  pose(ghost,pointState({q:b.q.map((q,k)=>a.q[k]+(q-a.q[k])*fraction)}));
  $('path-position').value=duration()?Math.round(seconds/duration()*1000):0;
  $('path-time').textContent=`${seconds.toFixed(1)} / ${duration().toFixed(1)} s`;
}
function reset(){camera.position.set(1.1,-1.4,1.0);orbit.target.set(0,0,.34);orbit.update();}
try{
  scene=new THREE.Scene();scene.background=new THREE.Color(0x101c22);
  camera=new THREE.PerspectiveCamera(42,1,.01,30);camera.up.set(0,0,1);
  renderer=new THREE.WebGLRenderer({antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  viewport.append(renderer.domElement);
  scene.add(new THREE.HemisphereLight(0xe6ffff,0x26302c,2));
  const light=new THREE.DirectionalLight(0xffffff,3);light.position.set(1,-2,3);scene.add(light);
  const grid=new THREE.GridHelper(2,20,0x3b6969,0x254044);grid.rotation.x=Math.PI/2;scene.add(grid);
  orbit=new OrbitControls(camera,renderer.domElement);orbit.enableDamping=true;orbit.minDistance=.2;orbit.maxDistance=4;reset();
  new ResizeObserver(()=>{const w=viewport.clientWidth,h=viewport.clientHeight;if(!w||!h)return;renderer.setSize(w,h);camera.aspect=w/h;camera.updateProjectionMatrix();}).observe(viewport);
  let previous=performance.now();
  renderer.setAnimationLoop(now=>{
    const dt=Math.min(.1,(now-previous)/1000);previous=now;
    if(playing&&duration()>0){elapsed+=dt;if(elapsed>duration()){elapsed=duration();playing=false;$('play-path').textContent='▶ 回放轨迹';}setProgress(elapsed);}
    if(document.body.dataset.page==='moveit'){orbit.update();renderer.render(scene,camera);}
  });
}catch(error){$('model-status').textContent='3D 初始化失败：'+error.message;}
$('reset-view').addEventListener('click',()=>{if(orbit)reset();});
$('show-axes').addEventListener('change',updateLive);
$('play-path').addEventListener('click',()=>{if(!trajectory)return;if(!playing&&elapsed>=duration())elapsed=0;playing=!playing;$('play-path').textContent=playing?'Ⅱ 暂停预览':'▶ 回放轨迹';});
$('path-position').addEventListener('input',()=>{playing=false;$('play-path').textContent='▶ 回放轨迹';elapsed=Number($('path-position').value)/1000*duration();setProgress(elapsed);});
window.addEventListener('nero-state',event=>{latestState=event.detail;updateLive();});

async function cameraFrame(){
  if(frameBusy||!mediaState||!window.neroConsole?.session())return;
  if(mediaState.mode!=='demo'&&!mediaState.frame_fresh){
    $('camera-stale').hidden=!imageURL;
    if(!imageURL){$('camera-empty').hidden=false;$('camera-empty').textContent=mediaState.status;}
    return;
  }
  if(mediaState.mode!=='demo'&&frameId===mediaState.frame_id)return;
  frameBusy=true;
  try{
    const s=window.neroConsole.session();
    const response=await fetch('/api/camera',{headers:{'X-Control-Token':s.token,'X-Client-ID':s.client},signal:AbortSignal.timeout(2000)});
    if(response.status!==200){$('camera-stale').hidden=false;return;}
    const blob=await response.blob(), next=URL.createObjectURL(blob), old=imageURL;
    imageURL=next;$('camera-image').src=next;$('camera-image').hidden=false;$('camera-empty').hidden=true;$('camera-stale').hidden=true;
    if(old)URL.revokeObjectURL(old);frameId=mediaState.frame_id;
  }catch{$('camera-stale').hidden=false;}
  finally{frameBusy=false;}
}
async function pollMedia(){
  const app=window.neroConsole;if(!app?.session()||busy)return;
  busy=true;
  try{
    const m=await app.api('/api/media');
    if(mediaState&&(mediaState.mode!==m.mode||mediaState.topic!==m.topic)){
      $('camera-image').hidden=true;$('camera-empty').hidden=false;
      if(imageURL)URL.revokeObjectURL(imageURL);imageURL=null;frameId=-1;
    }
    mediaState=m;
    $('camera-status').textContent=`${m.status}${m.frame_age_ms!==null?' · '+m.frame_age_ms+' ms':''}`;
    $('camera-tag').textContent=m.mode==='demo'?'模拟画面':m.frame_fresh?'实时':'无有效画面';
    const select=$('camera-topic');const old=select.value;
    const options=m.topics.map(t=>t.name);
    if(JSON.stringify([...select.options].map(o=>o.value))!==JSON.stringify(options)){
      select.replaceChildren();for(const name of options){const opt=document.createElement('option');opt.value=name;opt.textContent=name;select.append(opt);}
      if(!options.length){const opt=document.createElement('option');opt.value='';opt.textContent='没有发现图像话题';select.append(opt);}
    }
    select.value=options.includes(m.topic)?m.topic:old;
    const canSelect=latestState?.owner&&m.mode==='real';select.disabled=!canSelect||!options.length;$('camera-rescan').disabled=!canSelect;
    if(modelVersion!==m.model_revision&&renderer){await loadModel(await app.api('/api/model'));modelVersion=m.model_revision;}
    if(trajectoryVersion!==m.trajectory_id){
      trajectory=await app.api('/api/trajectory');trajectoryVersion=m.trajectory_id;playing=false;
      $('play-path').disabled=$('path-position').disabled=!trajectory;
      $('play-path').textContent='▶ 回放轨迹';drawTrajectory();
    }
    $('path-status').textContent=trajectory?`${trajectory.source} · ${trajectory.points.length} 个采样点 · ${m.trajectory_age_s}s 前更新 · 仅预览`:'等待 /display_planned_path；回放不会执行真机运动。';
    await cameraFrame();
  }catch(error){$('camera-status').textContent='可视化通道不可用：'+error.message;$('camera-stale').hidden=!imageURL;}
  finally{busy=false;}
}
$('camera-topic').addEventListener('change',async()=>{
  try{await window.neroConsole.api('/api/media',{action:'select',topic:$('camera-topic').value});await pollMedia();}
  catch(e){window.neroConsole.toast(e.message);}
});
$('camera-rescan').addEventListener('click',async()=>{
  try{await window.neroConsole.api('/api/media',{action:'rescan'});}
  catch(e){window.neroConsole.toast(e.message);}
});
setInterval(pollMedia,500);
