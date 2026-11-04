let armPreviewBlob=null;
async function startVisionCamera(){
 if(visionCameraClosed||document.hidden||visionRequest)return;
 clearTimeout(visionCameraTimer);const generation=visionGeneration,started=performance.now();
 const request=new AbortController();visionRequest=request;const timeout=setTimeout(()=>request.abort(),7000);let next=null,failed=false;
 try{
  const response=await fetch('/frame/color.jpg?live='+Date.now(),{cache:'no-store',credentials:'same-origin',signal:request.signal});
  if(response.redirected||response.status===401)throw Error('登录已失效，请刷新并重新登录');
  if(!response.ok)throw Error('图像接口 HTTP '+response.status);
  if(!(response.headers.get('Content-Type')||'').startsWith('image/jpeg'))throw Error('图像接口没有返回JPEG，请检查登录状态');
  const frame=await response.blob();if(!frame.size)throw Error('收到空图像');
  if(generation!==visionGeneration||document.hidden||visionCameraClosed)return;
  next=URL.createObjectURL(frame);
  const decoded=new Image();decoded.src=next;
  if(decoded.decode)await decoded.decode();
  if(generation!==visionGeneration||document.hidden||visionCameraClosed)return;
  const previous=armPreviewBlob;armPreviewBlob=next;next=null;
  visionCamera.onload=()=>{if(previous)URL.revokeObjectURL(previous);};
  visionCamera.onerror=()=>{if(previous)URL.revokeObjectURL(previous);visionCameraStatus.textContent='浏览器显示图像失败';};
  visionCamera.src=armPreviewBlob;
  visionCameraStatus.textContent='机械臂实时画面 · '+Math.round(performance.now()-started)+' ms';
 }catch(error){failed=true;if(generation===visionGeneration&&!document.hidden)visionCameraStatus.textContent=error.name==='AbortError'?'图像下载超时，已取消旧请求；保留最后一帧':error.message+'；保留最后一帧';}
 finally{clearTimeout(timeout);if(next)URL.revokeObjectURL(next);if(visionRequest===request)visionRequest=null;if(!visionCameraClosed&&!document.hidden)visionCameraTimer=setTimeout(startVisionCamera,failed?1500:Math.max(150,500-(performance.now()-started)));}
}
function stopVisionCamera(){visionGeneration++;clearTimeout(visionCameraTimer);visionRequest?.abort();}
