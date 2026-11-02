if(document.getElementById('prepareArm')&&!document.getElementById('recoverControl')){const b=document.createElement('button');b.id='recoverControl';b.textContent='一键恢复控制';b.onclick=()=>prepareArmExecution(true);document.getElementById('prepareArm').before(b);}
async function prepareArmExecution(recover=false){
 if(armPreparation)return;
 if(!recover&&(holding!==null||armData?.telemetry?.busy||armData?.telemetry?.holding)){document.getElementById('prepareArmStatus').textContent='请先停止当前动作';return;}
 if(recover&&holding!==null)releaseArm();
 const flow=new AbortController();armPreparation=flow;document.getElementById('prepareArm').disabled=true;document.getElementById('recoverControl').disabled=true;const started=performance.now();
 const note=text=>{if(!flow.signal.aborted)document.getElementById('prepareArmStatus').textContent=text+' · 已用 '+((performance.now()-started)/1000).toFixed(1)+' 秒';};
 async function request(path,data){
  if(flow.signal.aborted)throw Error('准备已取消');
  const timeout=new AbortController(),abort=()=>timeout.abort();flow.signal.addEventListener('abort',abort,{once:true});
  const timer=setTimeout(()=>timeout.abort(),5000);
  try{const response=await fetch(path,{method:data?'POST':'GET',cache:'no-store',headers:data?{'Content-Type':'application/json'}:{},body:data?JSON.stringify({...data,client:armClient}):undefined,signal:timeout.signal});if(!response.ok)throw Error('接口 HTTP '+response.status);const result=await response.json();if(data&&!result.ok)throw Error(result.message||'操作未提交');return result;}
  finally{clearTimeout(timer);flow.signal.removeEventListener('abort',abort);}
 }
 async function waitReady(label,predicate,seconds=25){
  note(label);const deadline=Date.now()+seconds*1000;
  while(Date.now()<deadline){const s=await request('/api/arm/status');if(flow.signal.aborted)throw Error('准备已取消');if(s.telemetry?.error)throw Error('机械臂故障码 '+s.telemetry.error);if(predicate(s))return s;if(label.startsWith('4/5')||label.startsWith('5/5')){const why=s.limit_recovery?.phase==='failed'?s.limit_recovery.message:s.jog_reason;note(label+' '+(why||'等待规划反馈'));if(why?.includes('起点超限')||s.limit_recovery?.phase==='failed')throw Error(why);}await new Promise(resolve=>setTimeout(resolve,recover?180:350));}
  throw Error(label+'超时；请查看控制模式、服务及状态对齐提示');
 }
 try{
  let s=await request('/api/arm/status');
  if(s.telemetry?.arm_status===1)throw Error('机械臂处于急停状态，禁止自动使能；需先排查超限和保持状态');
  if(!recover&&!s.execution_ready&&(s.jog_reason?.includes('起点超限')||s.limit_recovery?.phase==='failed'))throw Error(s.limit_recovery?.phase==='failed'?s.limit_recovery.message:s.jog_reason);
  const needsRetreat=s=>Object.entries(s.joint_limits_deg||{}).some(([n,[lo,hi]])=>{const q=s.telemetry?.joints?.[n];return typeof q!=='number'||!Number.isFinite(q)||q*180/Math.PI<lo+.25||q*180/Math.PI>hi-.25;});
  if(recover){
   note('1/4 重新请求停止，核验真实停稳…');await request('/api/arm',{cmd:'stop'});
   s=await waitReady('1/4 确认停止与输出关闭…',s=>s.telemetry?.fresh&&!s.telemetry.stop_pending&&!s.telemetry.busy&&!s.telemetry.holding&&!s.telemetry.controller_active&&!s.servo_driver_active&&!s.jog_reason?.includes('停止未确认'),5);
   if(s.telemetry.arm_status!==0)throw Error('当前驱动状态 '+s.telemetry.arm_status+'，需先检查设备；未启动恢复运动');
  }
  if(s.execution_ready&&!s.reseed_required&&!needsRetreat(s)&&s.limit_recovery?.phase!=='failed'){note('恢复完成 · 当前控制已就绪，无需回初始位');return;}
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
  s=await waitReady('4/5 等待 MoveIt 服务…',s=>s.telemetry?.moveit,35);
  if(!s.execution_ready&&s.planning_reason?.startsWith('MoveIt')){
   note('5/5 按当前位置对齐规划控制器…');await request('/api/arm',{cmd:'sync_planning'});
  }
  await waitReady(recover?'5/5 核验控制与限位回退…':'5/5 按当前位置对齐控制器…',s=>s.execution_ready&&s.limit_recovery?.phase!=='failed'&&!['planning','executing','verifying'].includes(s.limit_recovery?.phase)&&(!recover||!needsRetreat(s)),recover?10:45);
  if(flow.signal.aborted)throw Error('准备已取消');note(recover?'恢复完成 · 可重新操作，原任务不会自动继续':'准备完成 · 可执行直接控制或目标规划');
 }catch(e){if(!flow.signal.aborted)note('准备未完成：'+e.message);}
 finally{if(armPreparation===flow){armPreparation=null;document.getElementById('prepareArm').disabled=false;document.getElementById('recoverControl').disabled=false;}}
}
