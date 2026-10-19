const assert=require('node:assert/strict');
let holding=null,armData={},armPreparation=null,armClient='test';
const elements=new Map();
const document={getElementById(id){if(!elements.has(id))elements.set(id,{});return elements.get(id);}};
async function scenario(mode){
 let calls=[];
 let state={execution_ready:mode==='ready',enable_service:true,teach_service:true,teach_active:mode==='teach',teach_pending:false,control_mode_fresh:true,control_mode:mode==='teach'?2:1,teach_result_serial:0,enable_result_serial:0,telemetry:{moveit:true}};
 global.fetch=async(path,options)=>{
  if(options.body){const d=JSON.parse(options.body);calls.push(d.cmd);
   if(d.cmd==='teach_off')Object.assign(state,{teach_result_serial:1,teach_result_ok:true,teach_active:false,control_mode:1});
   if(d.cmd==='enable')Object.assign(state,{enable_result_serial:1,enabled_result:true,execution_ready:true});
  }
  return {ok:true,json:async()=>options.body?{ok:true}:{...state}};
 };
 await prepareArmExecution();return calls;
}
async function prepareArmExecution(){
 if(armPreparation)return;
 if(holding!==null||armData?.telemetry?.busy||armData?.telemetry?.holding){document.getElementById('prepareArmStatus').textContent='请先停止当前动作';return;}
 const flow=new AbortController();armPreparation=flow;document.getElementById('prepareArm').disabled=true;
 const note=text=>{if(!flow.signal.aborted)document.getElementById('prepareArmStatus').textContent=text;};
 async function request(path,data){
  if(flow.signal.aborted)throw Error('准备已取消');
  const timeout=new AbortController(),abort=()=>timeout.abort();flow.signal.addEventListener('abort',abort,{once:true});
  const timer=setTimeout(()=>timeout.abort(),5000);
  try{const response=await fetch(path,{method:data?'POST':'GET',cache:'no-store',headers:data?{'Content-Type':'application/json'}:{},body:data?JSON.stringify({...data,client:armClient}):undefined,signal:timeout.signal});if(!response.ok)throw Error('接口 HTTP '+response.status);const result=await response.json();if(data&&!result.ok)throw Error(result.message||'操作未提交');return result;}
  finally{clearTimeout(timer);flow.signal.removeEventListener('abort',abort);}
 }
 async function waitReady(label,predicate,seconds=25){
  note(label);const deadline=Date.now()+seconds*1000;
  while(Date.now()<deadline){const s=await request('/api/arm/status');if(flow.signal.aborted)throw Error('准备已取消');if(s.telemetry?.error)throw Error('机械臂故障码 '+s.telemetry.error);if(predicate(s))return s;if(label.startsWith('5/5'))note(label+' '+(s.jog_reason||s.event?.message||'等待规划反馈'));await new Promise(resolve=>setTimeout(resolve,350));}
  throw Error(label+'超时；请查看控制模式、服务及状态对齐提示');
 }
 try{
  let s=await request('/api/arm/status');
  if(s.execution_ready){note('准备完成 · 当前已就绪');return;}
  if(!s.enable_service){note('1/5 启动机械臂驱动…');await request('/api/arm',{cmd:'driver'});}
  s=await waitReady('1/5 等待驱动与示教接口就绪…',s=>s.enable_service&&s.teach_service);
  if(s.teach_active||s.teach_pending||!s.control_mode_fresh||s.control_mode!==1){
  const teachSerial=s.teach_result_serial;
  note('2/5 退出示教，恢复轨迹控制…');await request('/api/arm',{cmd:'teach_off'});
  s=await waitReady('2/5 等待正常控制模式…',s=>{if(s.teach_result_serial!==teachSerial&&s.teach_result_ok===false)throw Error(s.event?.message||'退出示教失败');return s.teach_result_serial!==teachSerial&&s.teach_result_ok===true&&!s.teach_pending&&!s.teach_active&&s.control_mode_fresh&&s.control_mode===1;});
  }else{note('2/5 当前已是正常控制模式，保留现有对齐状态');}
  const enableSerial=s.enable_result_serial;
  note('3/5 使能机械臂…');await request('/api/arm',{cmd:'enable'});
  await waitReady('3/5 等待使能结果…',s=>s.enable_result_serial!==enableSerial&&s.enabled_result===true&&s.control_mode_fresh&&s.control_mode===1);
  s=await request('/api/arm/status');
  if(!s.telemetry?.moveit){note('4/5 启动规划服务…');await request('/api/arm',{cmd:'moveit'});}
  await waitReady('4/5 等待 MoveIt 服务…',s=>s.telemetry?.moveit,35);
  await waitReady('5/5 按当前位置对齐控制器…',s=>s.execution_ready,45);
  if(flow.signal.aborted)throw Error('准备已取消');note('准备完成 · 可执行直接控制或目标规划');
 }catch(e){if(!flow.signal.aborted)note('准备未完成：'+e.message);}
 finally{if(armPreparation===flow){armPreparation=null;document.getElementById('prepareArm').disabled=false;}}
}

(async()=>{
assert.deepEqual(await scenario('ready'),[]);
assert.deepEqual(await scenario('normal'),['enable']);
assert.deepEqual(await scenario('teach'),['teach_off','enable']);
console.log('PASS: ready state sends no commands; normal mode skips redundant teach exit; teach mode still waits for successful exit and enable');
})().catch(e=>{console.error(e);process.exitCode=1});

