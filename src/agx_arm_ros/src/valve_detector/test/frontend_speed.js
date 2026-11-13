// Run the actual browser speed binding without HTTP, sockets or robot objects.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync(path.join(__dirname,'../../agx_studio_web/static/speed_settings_ui-1.html'),'utf8');
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
class Input {
 constructor(id,value='30',min='0',max=''){Object.assign(this,{id,value,min,max,dataset:{},isConnected:true,disabled:false,listeners:{},attrs:{}});}
 addEventListener(k,fn){(this.listeners[k]??=[]).push(fn);}
 setAttribute(k,v){this.attrs[k]=v;}
 setCustomValidity(v){this.error=v;}
 matches(){return !!this.dataset.motionSpeedKey;}
 querySelectorAll(){return [];}
 emit(name){for(const fn of this.listeners[name]||[])fn();}
}
const ids=['speedMm','xyzSpeed','speedDeg','recognitionSpeedDeg','armSpeedDeg','rotationSpeedDeg','initialSpeed','handleHorizontalSpeed','handleVerticalSpeed','chassisDirectionLinear','chassisDirectionAngular'];
const inputs=Object.fromEntries(ids.map(id=>[id,new Input(id)]));
Object.assign(inputs.xyzSpeed,{value:'5',max:'10'});
Object.assign(inputs.chassisDirectionLinear,{value:'0.8',min:'0.2',max:'1.5'});
Object.assign(inputs.chassisDirectionAngular,{value:'0.5',min:'0.05',max:'1'});
const storage=new Map([['agx.motion.speed.linear','17'],['agx.motion.speed.return-angular','21'],['agx.motion.speed.v2.chassis-linear','2.4']]);
const events={},dynamic=[];
const document={readyState:'complete',activeElement:null,getElementById:id=>inputs[id],querySelectorAll:()=>dynamic};
const window={addEventListener(k,fn){(events[k]??=[]).push(fn);}};
const context={document,window,localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)}};
vm.runInNewContext(script,context);
const speeds=window.agxMotionSpeed;
assert.equal(inputs.speedMm.value,'17');assert.equal(inputs.xyzSpeed.value,'5');
assert.equal(inputs.chassisDirectionLinear.value,'0.8'); // Ignore obsolete over-limit cache.
inputs.speedMm.value='7';inputs.speedMm.emit('input');assert.equal(inputs.xyzSpeed.value,'5');
inputs.recognitionSpeedDeg.value='12';inputs.recognitionSpeedDeg.emit('input');
assert.equal(inputs.armSpeedDeg.value,'21');assert.equal(inputs.rotationSpeedDeg.value,'30');
for(const value of ['','0','-1','Infinity','NaN','1e999']){
 inputs.speedMm.value=value;inputs.speedMm.emit('input');assert.throws(()=>speeds.read(inputs.speedMm));
 assert.equal(storage.get('agx.motion.speed.v2.jog-linear'),'7');
}
inputs.chassisDirectionLinear.value='1.5';inputs.chassisDirectionLinear.emit('input');assert.equal(speeds.read(inputs.chassisDirectionLinear),1.5);
inputs.chassisDirectionLinear.value='1.50001';inputs.chassisDirectionLinear.emit('input');assert.throws(()=>speeds.read(inputs.chassisDirectionLinear));
assert.equal(storage.get('agx.motion.speed.v2.chassis-linear'),'1.5');
const a=new Input('a','8'),b=new Input('b','9');a.dataset.motionSpeedKey='custom-a.angular';b.dataset.motionSpeedKey='custom-b.angular';dynamic.push(a,b);speeds.bind();
a.value='13';a.emit('input');assert.equal(b.value,'9');assert.equal(storage.get('agx.motion.speed.v2.custom-a.angular'),'13');
const step=new Input('step','14');step.dataset.motionSpeedKey='task-step.angular';step.dataset.motionSpeedPersist='false';dynamic.push(step);speeds.bind();step.value='19';step.emit('input');assert.equal(storage.has('agx.motion.speed.v2.task-step.angular'),false);
for(const fn of events.storage)fn({key:'agx.motion.speed.v2.custom-a.angular',newValue:'15'});assert.equal(a.value,'15');assert.equal(b.value,'9');assert.equal(step.value,'19');
document.activeElement=a;for(const fn of events.storage)fn({key:'agx.motion.speed.v2.custom-a.angular',newValue:'16'});assert.equal(a.value,'15');
document.activeElement=null;a.disabled=true;for(const fn of events.storage)fn({key:'agx.motion.speed.v2.custom-a.angular',newValue:'16'});assert.equal(a.value,'15');
vm.runInNewContext(script,context);assert.equal(inputs.speedMm.listeners.input.length,1);
const other=new Input('offline','4');other.dataset.motionSpeedKey='storage-failure';dynamic.push(other);context.localStorage.getItem=()=>{throw Error('storage unavailable');};context.localStorage.setItem=()=>{throw Error('storage unavailable');};speeds.bind();other.value='6';assert.equal(speeds.remember(other),true);assert.equal(speeds.read(other),6);
console.log('PASS independent action speeds, numeric validation, 1.5 m/s cap, migration, dynamic controls, storage isolation and failure');
