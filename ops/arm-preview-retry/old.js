async function startVisionCamera(){
 if(visionCameraClosed||document.hidden||visionRequest)return;
 clearTimeout(visionCameraTimer);const generation=visionGeneration,started=performance.now();
 const request=new AbortController();visionRequest=request;
 const image=new Image(),url='/frame/color.jpg?live='+Date.now();let timeout;
 try{
  await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(Error('相机图像加载失败'));timeout=setTimeout(()=>reject(Error('相机超时')),5000);request.signal.addEventListener('abort',()=>reject(Error('cancelled')),{once:true});image.src=url;});
  if(generation!==visionGeneration||document.hidden||visionCameraClosed)return;
  visionCamera.onload=()=>{if(generation===visionGeneration)visionCameraStatus.textContent='机械臂实时画面 · '+Math.round(performance.now()-started)+' ms';};
  visionCamera.onerror=()=>{visionCameraStatus.textContent='机械臂图像显示失败，正在重试…';};
  visionCamera.src=url;
 }catch(error){if(generation===visionGeneration&&!document.hidden)visionCameraStatus.textContent='机械臂相机暂不可用，正在重试…';}
 finally{clearTimeout(timeout);image.onload=image.onerror=null;if(visionRequest===request)visionRequest=null;if(!visionCameraClosed&&!document.hidden)visionCameraTimer=setTimeout(startVisionCamera,500);}
}
function stopVisionCamera(){visionGeneration++;clearTimeout(visionCameraTimer);visionRequest?.abort();}
