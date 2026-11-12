"""Independent arm RGB panel and formal gimbal control mounting."""
import re
from agx_studio_common.static_resources import static_text

VISION_LOADER = "async function startVisionCamera(){\n if(visionCameraClosed||document.hidden||visionRequest)return;\n clearTimeout(visionCameraTimer);const generation=visionGeneration,started=performance.now();\n const request=new AbortController();visionRequest=request;\n const image=new Image(),url='/frame/color.jpg?live='+Date.now();let timeout;\n try{\n  await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(Error('相机图像加载失败'));timeout=setTimeout(()=>reject(Error('相机超时')),5000);request.signal.addEventListener('abort',()=>reject(Error('cancelled')),{once:true});image.src=url;});\n  if(generation!==visionGeneration||document.hidden||visionCameraClosed)return;\n  visionCamera.onload=()=>{if(generation===visionGeneration)visionCameraStatus.textContent='机械臂实时画面 · '+Math.round(performance.now()-started)+' ms';};\n  visionCamera.onerror=()=>{visionCameraStatus.textContent='当前不是实时状态：机械臂图像显示失败，正在重试…';};\n  visionCamera.src=url;\n }catch(error){if(generation===visionGeneration&&!document.hidden)visionCameraStatus.textContent='当前不是实时状态：机械臂相机暂不可用，正在重试…';}\n finally{clearTimeout(timeout);image.onload=image.onerror=null;if(visionRequest===request)visionRequest=null;if(!visionCameraClosed&&!document.hidden)visionCameraTimer=setTimeout(startVisionCamera,500);}\n}\nfunction stopVisionCamera(){visionGeneration++;clearTimeout(visionCameraTimer);visionRequest?.abort();}\n"


def _gimbal_markup():
    return static_text('gimbal_ui-1.html', 'agx_studio_web')


def use_arm_camera(raw):
    html=raw.decode('utf-8') if isinstance(raw,bytes) else raw
    pattern=r'(?:async )?function startVisionCamera\(\).*?(?=const camera=)'
    html=re.sub(pattern,lambda _:VISION_LOADER,html,count=1,flags=re.S)
    for title in ('相机视野','云台实时画面'):
        html=html.replace('<strong>'+title+'</strong>','<strong>机械臂相机实时画面</strong>',1)
    html=html.replace('alt="相机视野实时画面"','alt="机械臂相机实时画面"',1)
    gimbal=_gimbal_markup()
    if 'class="gimbal-panel"' in html and 'id="gimbalControls"' in html:
        pass
    elif 'id="gimbalControls"' in html:
        html=re.sub(r'<div id="gimbalControls"[\s\S]*?</div>\s*(?=</section>)', gimbal, html, count=1)
    else:
        pattern=r'(<img\b[^>]*id="chassisDirectionDogCamera"[^>]*>\s*</div>)(\s*</section>)'
        html=re.sub(pattern,lambda m:m.group(1)+gimbal+m.group(2),html,count=1)
    # Start the gimbal feed on first page load, not only on visibility/online events.
    start=html.find('async function refreshDogCamera()')
    end=html.find("document.addEventListener('visibilitychange'", start)
    if start >= 0 and end > start:
        block=html[start:end]
        block=block.replace("camera.onload=()=>{if(previousUrl)URL.revokeObjectURL(previousUrl);};", "camera.onload=()=>{if(previousUrl)URL.revokeObjectURL(previousUrl);cameraStatus.textContent='云台实时画面 · '+new Date().toLocaleTimeString();};camera.onerror=()=>{cameraStatus.textContent='当前不是实时状态：云台图片显示失败，正在重试…';};")
        block=block.replace("cameraStatus.textContent='实时画面 · '+new Date().toLocaleTimeString();", '')
        if not re.search(r'^refreshDogCamera\(\);',block,re.M):
            block += 'refreshDogCamera();\n'
        html=html[:start]+block+html[end:]
    return html.encode('utf-8')
