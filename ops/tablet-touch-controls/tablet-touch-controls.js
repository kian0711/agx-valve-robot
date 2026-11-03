(()=>{
 if(document.getElementById('agx-touch-controls-style'))return;
 const style=document.createElement('style');style.id='agx-touch-controls-style';style.textContent=`
 body{-webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
 body input,body textarea,body [contenteditable=""],body [contenteditable="true"],body [data-allow-copy],body [data-allow-copy] *{-webkit-user-select:text;user-select:text;-webkit-touch-callout:default}
 :where(button,a,[role="button"]){touch-action:manipulation}
 img,canvas{-webkit-user-drag:none;-webkit-touch-callout:none}
 `;document.head.appendChild(style);
 const element=e=>e.target instanceof Element?e.target:e.target?.parentElement;
 const editable=e=>!!element(e)?.closest('input,textarea,select,[contenteditable=""],[contenteditable="true"],[data-allow-copy]');
 document.addEventListener('contextmenu',e=>{if(!editable(e))e.preventDefault();},{capture:true});
 document.addEventListener('selectstart',e=>{if(!editable(e))e.preventDefault();},{capture:true});
 document.addEventListener('dragstart',e=>{if(!editable(e)&&element(e)?.closest('img,canvas,button,a,[role="button"]'))e.preventDefault();},{capture:true});
 // Never intercept pointer/touch release or synthesize control clicks.
})();
