"""Independent arm RGB panel and stable gimbal control mounting."""
import re

VISION_LOADER = "async function startVisionCamera(){\n if(visionCameraClosed||document.hidden||visionRequest)return;\n clearTimeout(visionCameraTimer);const generation=visionGeneration,started=performance.now();\n const request=new AbortController();visionRequest=request;\n const image=new Image(),url='/frame/color.jpg?live='+Date.now();let timeout;\n try{\n  await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(Error('相机图像加载失败'));timeout=setTimeout(()=>reject(Error('相机超时')),5000);request.signal.addEventListener('abort',()=>reject(Error('cancelled')),{once:true});image.src=url;});\n  if(generation!==visionGeneration||document.hidden||visionCameraClosed)return;\n  visionCamera.onload=()=>{if(generation===visionGeneration)visionCameraStatus.textContent='机械臂实时画面 · '+Math.round(performance.now()-started)+' ms';};\n  visionCamera.onerror=()=>{visionCameraStatus.textContent='机械臂图像显示失败，正在重试…';};\n  visionCamera.src=url;\n }catch(error){if(generation===visionGeneration&&!document.hidden)visionCameraStatus.textContent='机械臂相机暂不可用，正在重试…';}\n finally{clearTimeout(timeout);image.onload=image.onerror=null;if(visionRequest===request)visionRequest=null;if(!visionCameraClosed&&!document.hidden)visionCameraTimer=setTimeout(startVisionCamera,500);}\n}\nfunction stopVisionCamera(){visionGeneration++;clearTimeout(visionCameraTimer);visionRequest?.abort();}\n"
GIMBAL_CONTROLS = '<div id="gimbalControls" style="padding:12px;border-top:1px solid #dedfe4">\n<strong>云台方向与开机位置</strong><small style="display:block;margin:6px 0">每次点击微调 2°；保存读取实际角度，不立即转动。</small>\n<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px"><span></span><button type="button" data-gimbal="up">↑ 上仰</button><span></span><button type="button" data-gimbal="left">← 左转</button><button type="button" data-gimbal="stop">停止云台</button><button type="button" data-gimbal="right">右转 →</button><span></span><button type="button" data-gimbal="down">↓ 下俯</button></div>\n<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px"><button type="button" data-gimbal="save_home">保存当前位置并设为开机位</button><button type="button" data-gimbal="restore_home">回到保存位置</button><button type="button" data-gimbal="disable_home">关闭开机回位</button></div>\n<p id="gimbalSavedState" role="status" style="margin:8px 0">正在读取保存位置…</p><p id="gimbalControlState" role="status" style="margin:4px 0">开机回位仅在 AGX 新启动时执行一次；刷新网页不触发。</p>\n</div>\n'

def use_arm_camera(raw):
    html=raw.decode('utf-8') if isinstance(raw,bytes) else raw
    pattern=r'(?:async )?function startVisionCamera\(\).*?(?=const camera=)'
    html=re.sub(pattern,lambda _:VISION_LOADER,html,count=1,flags=re.S)
    for title in ('相机视野','云台实时画面'):
        html=html.replace('<strong>'+title+'</strong>','<strong>机械臂相机实时画面</strong>',1)
    html=html.replace('alt="相机视野实时画面"','alt="机械臂相机实时画面"',1)
    if 'id="gimbalControls"' not in html:
        pattern=r'(<img\b[^>]*id="chassisDirectionDogCamera"[^>]*>\s*</div>)(\s*</section>)'
        html=re.sub(pattern,lambda m:m.group(1)+GIMBAL_CONTROLS+m.group(2),html,count=1)
    # Start the gimbal feed on first page load, not only on visibility/online events.
    start=html.find('async function refreshDogCamera()')
    end=html.find("document.addEventListener('visibilitychange'", start)
    if start >= 0 and end > start:
        block=html[start:end]
        block=block.replace("camera.onload=()=>{if(previousUrl)URL.revokeObjectURL(previousUrl);};", "camera.onload=()=>{if(previousUrl)URL.revokeObjectURL(previousUrl);cameraStatus.textContent='云台实时画面 · '+new Date().toLocaleTimeString();};camera.onerror=()=>{cameraStatus.textContent='云台图片显示失败，正在重试…';};")
        block=block.replace("cameraStatus.textContent='实时画面 · '+new Date().toLocaleTimeString();", '')
        if not re.search(r'^refreshDogCamera\(\);',block,re.M):
            block += 'refreshDogCamera();\n'
        html=html[:start]+block+html[end:]
    return html.encode('utf-8')
