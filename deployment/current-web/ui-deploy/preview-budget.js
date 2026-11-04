document.querySelectorAll('[data-camera-preview]').forEach(img=>{
 let timer=null,request=null,url=null,visible=false,closed=false,generation=0;
 img.removeAttribute('src');
 function pause(){generation++;clearTimeout(timer);request?.abort();}
 function schedule(delay=500){clearTimeout(timer);if(!closed&&visible&&!document.hidden)timer=setTimeout(update,delay);}
 async function update(){
  if(closed||!visible||document.hidden||request)return;
  const epoch=generation,c=new AbortController();request=c;let next=null,failed=false;
  const timeout=setTimeout(()=>c.abort(),4000);
  try{
   const source=img.dataset.cameraPreview;
   const r=await fetch('/frame/'+source+'.jpg?live='+Date.now(),{cache:'no-store',credentials:'same-origin',signal:c.signal,priority:'low'});
   if(!r.ok||r.redirected||!r.headers.get('Content-Type')?.startsWith('image/jpeg'))throw Error('Preview unavailable');
   const blob=await r.blob();if(!blob.size)throw Error('Empty preview');
   if(epoch!==generation||!visible||document.hidden||closed)return;
   next=URL.createObjectURL(blob);const decoded=new Image();decoded.src=next;if(decoded.decode)await decoded.decode();
   if(epoch!==generation||!visible||document.hidden||closed)return;
   const old=url;url=next;next=null;img.src=url;if(old)URL.revokeObjectURL(old);
  }catch(e){failed=true;}finally{clearTimeout(timeout);if(next)URL.revokeObjectURL(next);if(request===c)request=null;schedule(failed?1500:500);}
 }
 if('IntersectionObserver' in window){new IntersectionObserver(entries=>{visible=entries[0]?.isIntersecting===true;if(visible)schedule(0);else pause();},{rootMargin:'50px'}).observe(img);}else{visible=true;schedule();}
 document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();else schedule(0);});
 window.addEventListener('pagehide',()=>{closed=true;pause();if(url){URL.revokeObjectURL(url);url=null;}});
 window.addEventListener('pageshow',()=>{closed=false;schedule(0);});
});
