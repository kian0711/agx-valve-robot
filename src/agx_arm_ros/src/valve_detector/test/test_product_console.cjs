'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const dir=path.resolve(__dirname,'../../agx_studio_web/static');
// The browser module publishes its arm-message helper before its Node export.
global.window={};
const core=require(path.join(dir,'product_console.js'));
const page=fs.readFileSync(path.join(dir,'dog_ops_ui-1.html'),'utf8');
let passed=0;async function test(name,fn){await fn();passed++;console.log('PASS',name);}
async function main(){
await test('diagnostic allowlist excludes credentials, images, coordinates and full profile',()=>{
 const report=core.reportSnapshot({arm:{password:'secret-password',telemetry:{fresh:true,joints:[123],p:[11,22,33]},camera:'secret-image'},chassis:{data:{connected:true,token:'secret-token',pose:{x:11,y:22},localization:{valid:true}}},jobs:{data:[{id:'test',phase:'ready',profile:{name:'private-site',points:[{coordinates:'private-position'}]},events:[{at:1,message:'normal event',password:'secret-event'}]}]},unavailable:['video']},{version:'v1',password:'secret-release'});
 const json=JSON.stringify(report);for(const secret of ['secret-','private-','coordinates','joints','"pose"','"password"','"token"'])assert(!json.includes(secret),secret);
 assert.equal(report.chassis.connected,true);assert.equal(report.jobs[0].point_count,1);assert.deepEqual(report.unavailable,['video']);
});
await test('diagnostic text redacts quoted and bearer credentials',()=>{for(const input of ['password="two words"','"token":"test token"','Authorization: Bearer abc.123.xyz',"secret='some value'"]){const s=core.cleanText(input);assert(s.includes('[已隐藏]'));assert(!s.includes('two words'));assert(!s.includes('test token'));assert(!s.includes('abc.123.xyz'));assert(!s.includes('some value'));}});
await test('diagnostics bound histories and reject invalid numerics',()=>{const r=core.reportSnapshot({arm:{telemetry:{fresh:true,busy:NaN}},jobs:{data:Array.from({length:100},()=>({events:Array.from({length:100},()=>({message:'x'.repeat(2000)}))}))}},{});assert.equal(r.jobs.length,30);assert.equal(r.jobs[0].events.length,20);assert.equal(r.jobs[0].events[0].message.length,240);assert(!('busy' in r.arm.telemetry));});
await test('task failures never display a completed progress step',()=>{assert.equal(core.progress({phase:'failed'}).step,-1);assert.equal(core.progress({phase:'cancelled'}).step,-1);assert.equal(core.progress({phase:'done'}).step,5);assert.equal(core.progress({phase:'arm_running'}).step,3);assert.equal(core.progress({phase:'unknown'}).step,-1);});
await test('single flight suppresses duplicate effects and releases failures',async()=>{const once=core.singleFlight();let finish,calls=0;const first=once('save',()=>{calls++;return new Promise(r=>finish=r);});assert.deepEqual(await once('save',()=>calls++),{duplicate:true});finish();await first;assert.equal(calls,1);await assert.rejects(once('save',()=>Promise.reject(Error('failed'))));await once('save',()=>calls++);assert.equal(calls,2);});
const elements=new Map(),messages=[];const get=id=>{if(!elements.has(id))elements.set(id,{attrs:{},textContent:'',hidden:false,setAttribute(k,v){this.attrs[k]=v},removeAttribute(k){delete this.attrs[k]}});return elements.get(id);};
const context=vm.createContext({$:get,message:(...v)=>messages.push(v),Set,console,setTimeout:()=>1,clearTimeout(){}});
vm.runInContext(page.slice(page.indexOf('const operatorPending='),page.indexOf('const editorDraftKey=')),context);
await test('operator write gate keeps stop action independent',async()=>{let resolveSave,saves=0,stops=0;const pending=context.runAction('saveProfile',()=>{saves++;return new Promise(r=>resolveSave=r);});await context.runAction('createJob',()=>saves++);await context.runAction('stopQueue',()=>stops++);assert.equal(saves,1);assert.equal(stops,1);assert.equal(get('saveProfile').attrs['aria-busy'],'true');resolveSave();await pending;assert.equal(get('saveProfile').attrs['aria-busy'],undefined);});
await test('operator failure removes busy state and allows a later explicit retry',async()=>{await context.runAction('saveProfile',()=>Promise.reject(Error('failed')));let count=0;await context.runAction('saveProfile',()=>count++);assert.equal(count,1);assert.equal(get('saveProfile').attrs['aria-busy'],undefined);});
await test('saving an older edit revision does not erase newer draft edits',()=>{const saved=new Map();const ctx=vm.createContext({$:get,localStorage:{getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)},Date,JSON,Number,clearTimeout(){},setTimeout(){return 1},formProfile:()=>({})});const start=page.indexOf('const editorDraftKey='),end=page.indexOf('function validatedProfile()');vm.runInContext(page.slice(start,end),ctx);vm.runInContext('editorRevision=2;editorDirty=true;markEditorSaved(1)',ctx);assert.equal(vm.runInContext('editorDirty',ctx),true);vm.runInContext('markEditorSaved(2)',ctx);assert.equal(vm.runInContext('editorDirty',ctx),false);});
await test('all inline task scripts parse',()=>{for(const m of page.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g))new vm.Script(m[1]);});
console.log(`${passed} product console tests passed`);
}
main().catch(e=>{console.error(e);process.exitCode=1;});
