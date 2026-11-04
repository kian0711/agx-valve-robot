/* Receive-only arm video. The existing image loop remains the failure fallback. */
(()=>{
 'use strict';
 const image=document.getElementById('chassisDirectionVisionCamera');
 const label=document.getElementById('chassisDirectionVisionCameraStatus');
 if(!image||!label||!window.RTCPeerConnection||window.agxArmVideo)return;
 const container=image.parentElement,card=image.closest('.vision-camera')||container;
 const video=document.createElement('video');video.muted=true;video.autoplay=true;video.playsInline=true;
 video.setAttribute('aria-label','机械臂低延迟视频');video.id='armRtcVideo';
 video.style.cssText='display:none;width:100%;height:100%;object-fit:contain;background:#f3f5f8';
 container.append(video);
 let state='idle',pc=null,sid=null,request=null,generation=0,retryAt=0,started=0,lastFrameAt=0,lastFrames=0,lastStatsAt=0,lastLease=0,busy=false,monitor;
 function visible(){const r=container.getBoundingClientRect();return !document.hidden&&r.width>0&&r.height>0&&r.bottom>0&&r.top<innerHeight&&!card.classList.contains('arm-camera-folded');}
 function release(id){if(id)fetch('/api/arm-video/session/'+encodeURIComponent(id),{method:'DELETE',credentials:'same-origin',keepalive:true}).catch(()=>{});}
 function stop(fallback=false){
  generation++;request?.abort();request=null;const old=pc;pc=null;if(old)old.close();release(sid);sid=null;
  video.pause();video.srcObject=null;video.style.display='none';image.style.removeProperty('display');
  state=fallback?'fallback':'idle';if(fallback){retryAt=Date.now()+30000;label.textContent='视频连接暂不可用，正在回退图片预览';queueMicrotask(()=>window.dispatchEvent(new Event('agx-arm-video-wake')));}
  lastFrames=0;lastFrameAt=0;lastStatsAt=0;
 }
 function waitIce(peer,signal){return new Promise((resolve,reject)=>{
  if(peer.iceGatheringState==='complete')return resolve();
  const timer=setTimeout(()=>finish(Error('ICE timeout')),3500);
  function finish(error){clearTimeout(timer);peer.removeEventListener('icegatheringstatechange',changed);signal.removeEventListener('abort',aborted);error?reject(error):resolve();}
  function changed(){if(peer.iceGatheringState==='complete')finish();}
  function aborted(){finish(Error('Cancelled'));}
  peer.addEventListener('icegatheringstatechange',changed);signal.addEventListener('abort',aborted,{once:true});
 });}
 async function start(){
  if(state==='connecting'||state==='playing'||!visible())return;
  state='connecting';started=performance.now();lastLease=0;const epoch=++generation;
  const peer=new RTCPeerConnection({iceServers:[]});pc=peer;
  const controller=new AbortController();request=controller;const timeout=setTimeout(()=>controller.abort(),8000);
  label.textContent='正在连接低延迟视频…';
  peer.addTransceiver('video',{direction:'recvonly'});
  peer.ontrack=e=>{
   if(epoch!==generation)return;
   video.srcObject=e.streams[0]||new MediaStream([e.track]);
   video.play().catch(()=>{if(epoch===generation)stop(true);});
  };
  peer.onconnectionstatechange=()=>{if(epoch===generation&&['failed','closed'].includes(peer.connectionState))stop(true);};
  try{
   await peer.setLocalDescription(await peer.createOffer());await waitIce(peer,controller.signal);
   const response=await fetch('/api/arm-video/offer',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(peer.localDescription),signal:controller.signal});
   if(!response.ok||response.redirected)throw Error('Video negotiation failed');
   const answer=await response.json();
   if(epoch!==generation){release(answer.id);return;}
   sid=answer.id;await peer.setRemoteDescription({type:answer.type,sdp:answer.sdp});
  }catch(e){if(epoch===generation)stop(true);}finally{clearTimeout(timeout);if(request===controller)request=null;}
 }
 async function tick(){
  if(busy)return;busy=true;
  try{
   if(!visible()){if(pc)stop();return;}
   if(!pc){if(state!=='fallback'||Date.now()>=retryAt)start();return;}
   const peer=pc,epoch=generation,now=performance.now();
   if(state==='connecting'&&now-started>10000){stop(true);return;}
   const stats=await peer.getStats();if(epoch!==generation)return;
   let inbound=null,rtt=null;
   stats.forEach(s=>{if(s.type==='inbound-rtp'&&(s.kind==='video'||s.mediaType==='video'))inbound=s;if(s.type==='candidate-pair'&&s.state==='succeeded'&&s.nominated&&typeof s.currentRoundTripTime==='number')rtt=Math.round(s.currentRoundTripTime*1000);});
   const frames=inbound?.framesDecoded||0;
   if(frames>lastFrames){
    const fps=lastStatsAt?(frames-lastFrames)*1000/(now-lastStatsAt):0;
    lastFrameAt=now;state='playing';video.style.display='block';image.style.display='none';
    label.textContent='低延迟视频'+(fps?' · '+fps.toFixed(0)+' 帧/秒':'')+(rtt!==null?' · 网络往返 '+rtt+' ms':'');
   }else if(state==='playing'&&now-lastFrameAt>2500){stop(true);return;}
   lastFrames=frames;lastStatsAt=now;
   if(sid&&now-lastLease>10000){lastLease=now;const id=sid;fetch('/api/arm-video/session/'+encodeURIComponent(id),{method:'POST',credentials:'same-origin',signal:AbortSignal.timeout(5000)}).then(r=>{if(!r.ok&&epoch===generation)stop(true);}).catch(()=>{if(epoch===generation)stop(true);});}
  }catch(e){if(pc)stop(true);}finally{busy=false;}
 }
 // Called by the existing timer before starting any JPEG request.
 window.agxArmVideo={handle(){
  if(!visible()){if(pc)stop();return true;}
  if(state==='fallback'&&Date.now()<retryAt)return false;
  if(state==='idle'||state==='fallback')start();
  return true;
 }};
 document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
 window.addEventListener('pagehide',()=>{clearInterval(monitor);stop();});
 window.addEventListener('pageshow',()=>{clearInterval(monitor);monitor=setInterval(tick,1000);});
 monitor=setInterval(tick,1000);
})();
