// Preparation flow only: fake HTTP, no robot connection.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2],'utf8');
const code=source.slice(source.indexOf('function armAction('),source.indexOf('function sendRelease('));
async function run(cancel=false){
 const calls=[],elements=new Map();
 const s={enable_service:false,teach_service:false,telemetry:{fresh:true,error:0,moveit:false},
   teach_result_serial:0,teach_result_ok:null,enable_result_serial:0,enabled_result:true,
   teach_active:true,teach_pending:false,control_mode:6,control_mode_fresh:true,execution_ready:false};
 const scope={AbortController,Date,holding:null,armData:null,armClient:'test',
  window:{addEventListener(){}},setTimeout,clearTimeout,
  document:{getElementById(id){if(!elements.has(id))elements.set(id,{disabled:false,textContent:''});return elements.get(id);}},
  armPost:d=>calls.push(d.cmd),
  fetch:async(path,options={})=>{
   if(options.body){const d=JSON.parse(options.body);calls.push(d.cmd);
    if(d.cmd==='driver'){s.enable_service=s.teach_service=true;}
    if(d.cmd==='teach_off'){
     if(cancel)vm.runInContext("armAction('stop')",scope);
     else {s.teach_result_serial++;s.teach_result_ok=true;s.teach_active=false;s.control_mode=1;}
    }
    if(d.cmd==='enable'){s.enable_result_serial++;s.enabled_result=true;}
    if(d.cmd==='moveit'){s.telemetry.moveit=true;s.execution_ready=true;}
   }
   return {ok:true,json:async()=>options.body?{ok:true}:structuredClone(s)};
  }};
 vm.createContext(scope);vm.runInContext(code,scope);
 await vm.runInContext('prepareArmExecution()',scope);
 if(cancel){assert.deepEqual(calls,['driver','teach_off','stop']);assert.equal(elements.get('prepareArmStatus').textContent,'准备已取消');}
 else {assert.deepEqual(calls,['driver','teach_off','enable','moveit']);assert.match(elements.get('prepareArmStatus').textContent,/准备完成/);}
 assert.equal(elements.get('prepareArm').disabled,false);
 assert(!calls.some(c=>/jog_start|joint_start|execute/.test(c)));
}
(async()=>{await run();await run(true);console.log('PASS: ordered preparation, fresh acknowledgements, stop cancellation, no movement');})().catch(e=>{console.error(e);process.exitCode=1;});
