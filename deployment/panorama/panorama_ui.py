PANORAMA_HTML = r'''
<section class="card" id="panoramaPanel" style="margin-top:16px">
<div class="caption"><h2>左右全景</h2><span class="hint">手动转动相机 · 不控制机械臂</span></div>
<p class="hint">从左向右或从右向左逐张采集，相邻画面重叠 30%～50%。停稳后再拍；使用原始彩色图，不含识别标注。最多 8 张，原图和全景均保存在 Jetson。</p>
<div class="toolbar"><button id="panoCapture">采集当前画面</button><button id="panoStitch" disabled>拼接全景</button><button class="secondary" id="panoReset">新建一组</button></div>
<p class="hint" id="panoStatus" role="status">已采集 0 / 8 张</p>
<div id="panoFrames" style="display:flex;gap:10px;overflow-x:auto;margin:12px 0"></div>
<div id="panoResult" hidden><a id="panoDownload" download>下载全景原图</a><div style="overflow-x:auto;margin-top:12px"><img id="panoImage" alt="横向全景拼接结果" style="max-width:100%;max-height:500px;object-fit:contain"></div></div>
</section>
<script>
(()=>{const el=id=>document.getElementById(id);let frames=[],busy=false,job=null;
try{frames=JSON.parse(sessionStorage.getItem('valvePanoFrames')||'[]');if(!Array.isArray(frames))frames=[];}catch{frames=[];}
function render(){el('panoFrames').replaceChildren();frames.forEach((p,i)=>{const box=document.createElement('div'),img=document.createElement('img'),b=document.createElement('button');img.src=p.url;img.alt='原图 '+(i+1);img.style.cssText='width:140px;height:90px;object-fit:contain;display:block';b.textContent='移除 '+(i+1);b.disabled=busy;b.onclick=()=>{frames.splice(i,1);render();};box.append(img,b);el('panoFrames').append(box);});el('panoCapture').disabled=busy||frames.length>=8;el('panoStitch').disabled=busy||frames.length<2;el('panoReset').disabled=busy;try{sessionStorage.setItem('valvePanoFrames',JSON.stringify(frames));}catch{}}
async function post(url,data){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.message||'请求失败');return d;}
el('panoCapture').onclick=async()=>{busy=true;render();try{const d=await post('/api/photos/capture',{source:'color'});frames.push(d.photo);el('panoStatus').textContent='已采集 '+frames.length+' / 8 张，请缓慢转到下一视角，停稳后采集';}catch(e){el('panoStatus').textContent=e.message;}finally{busy=false;render();}};
el('panoReset').onclick=()=>{frames=[];job=null;el('panoResult').hidden=true;el('panoStatus').textContent='新的一组：原图仍保留在照片列表';render();};
el('panoStitch').onclick=async()=>{busy=true;render();el('panoResult').hidden=true;try{const d=await post('/api/panorama',{names:frames.map(p=>p.name)});job=d.job;el('panoStatus').textContent=d.message;}catch(e){busy=false;el('panoStatus').textContent=e.message;render();}};
async function poll(){try{const r=await fetch('/api/panorama',{cache:'no-store'});if(!r.ok)throw Error('拼接状态暂不可用');const d=await r.json();if(d.phase==='running'){busy=true;job=d.job;el('panoStatus').textContent=d.message;render();}else if(job&&d.job===job){busy=false;el('panoStatus').textContent=d.message;if(d.phase==='done'){el('panoImage').src=d.photo.url;el('panoDownload').href=d.photo.download_url;el('panoResult').hidden=false;document.getElementById('photoRefresh')?.click();}job=null;render();}}catch(e){if(job)el('panoStatus').textContent='连接中断，正在重新查询；不要重复提交';}finally{setTimeout(poll,1500);}}
render();el('panoStatus').textContent='已采集 '+frames.length+' / 8 张';poll();})();
</script>
'''
