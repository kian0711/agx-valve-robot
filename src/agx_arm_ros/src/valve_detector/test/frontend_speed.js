// Pure browser VM test: no robot objects, sockets or HTTP.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(path.join(__dirname,'../valve_detector/speed_settings_ui.py'),'utf8');
const script=source.match(/SPEED_SETTINGS_HTML = r'''([\s\S]*?)'''/)[1].replace(/<\/?script>/g,'');
const ids=['speedMm','xyzSpeed','speedDeg','recognitionSpeedDeg','armSpeedDeg','rotationSpeedDeg','initialSpeed','handleHorizontalSpeed','handleVerticalSpeed'];
const inputs=Object.fromEntries(ids.map(id=>[id,{value:'30',listeners:{},addEventListener(k,fn){this.listeners[k]=fn;}}]));
const storage=new Map([['agx.motion.speed.linear','999'],['agx.motion.speed.jog-angular','9.5']]);
vm.runInNewContext(script,{document:{readyState:'complete',getElementById:id=>inputs[id]},localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)}});
for(const id of ids)assert.equal(inputs[id].max,'10');
assert.equal(inputs.speedMm.value,'10');
assert.equal(inputs.speedDeg.value,'9.5');
inputs.speedMm.value='11';inputs.speedMm.listeners.input();assert.equal(storage.get('agx.motion.speed.linear'),'999');
inputs.speedMm.value='7';inputs.speedMm.listeners.input();assert.equal(inputs.xyzSpeed.value,'7');
inputs.rotationSpeedDeg.value='6';inputs.rotationSpeedDeg.listeners.input();assert.equal(inputs.initialSpeed.value,'10');
console.log('PASS speed caps, stale cache rejection, unit synchronization, independent pose speeds');
