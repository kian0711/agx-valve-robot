"""Persist explicitly entered motion speeds and synchronize matching units."""
SPEED_SETTINGS_HTML = r'''
<script>
(()=>{
function bind(){
 for(const [key,ids] of [['linear',['speedMm','xyzSpeed']],['jog-angular',['speedDeg']],['return-angular',['recognitionSpeedDeg','armSpeedDeg']]]){
  const inputs=ids.map(id=>document.getElementById(id)).filter(Boolean);if(!inputs.length)continue;
  const storageKey='agx.motion.speed.'+key;
  const valid=v=>Number.isFinite(Number(v))&&Number(v)>0;
  try{const saved=localStorage.getItem(storageKey);if(saved!==null&&valid(saved))inputs.forEach(input=>input.value=saved);}catch{}
  for(const input of inputs)input.addEventListener('input',()=>{
   if(!valid(input.value))return;
   for(const other of inputs)if(other!==input)other.value=input.value;
   try{localStorage.setItem(storageKey,input.value);}catch{}
  });
 }
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bind,{once:true});else bind();
})();
</script>
'''
