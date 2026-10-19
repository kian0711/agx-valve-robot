from pathlib import Path
import shutil,time,subprocess,json,urllib.request,ast
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');dest=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector')
changes={}
p=root/'web_arm.py';s=p.read_text();s=s.replace("'execution_ready': not reason and mode_fresh", "'execution_ready': not cartesian_reason and self.limit_recovery.get('phase') not in ('planning','executing','verifying','failed') and mode_fresh",1)
# Surface measured limit violations even when the planner is also unavailable.
s=s.replace("        if not cartesian_reason:\n            actual =", "        if fresh and not self.teach_active and not self.teach_pending:\n            actual =",1)
changes[p.name]=s
p=root/'arm_ui.py';s=p.read_text()
s=s.replace("if(label.startsWith('5/5'))note(label+' '+(s.jog_reason||s.event?.message||'等待规划反馈'));", "if(label.startsWith('4/5')||label.startsWith('5/5')){const why=s.limit_recovery?.phase==='failed'?s.limit_recovery.message:s.jog_reason;note(label+' '+(why||'等待规划反馈'));if(why?.includes('起点超限')||s.limit_recovery?.phase==='failed')throw Error(why);}",1)
anchor="document.getElementById('prepareArm').disabled=!!armPreparation||holding!==null||!!t.busy||!!t.holding;"
assert anchor in s
s=s.replace(anchor,anchor+"\nif(!armPreparation&&!armData.execution_ready)document.getElementById('prepareArmStatus').textContent='准备未完成：'+(armData.limit_recovery?.phase==='failed'?armData.limit_recovery.message:armData.jog_reason||(!t.moveit?'规划服务未就绪':'使能或执行条件尚未满足'));",1)
changes[p.name]=s
for n,s in changes.items():compile(s,n,'exec')
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4));assert not any(a['telemetry'].get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active')
for name,s in changes.items():
 for folder in [root,dest]:
  p=folder/name;shutil.copy2(p,str(p)+'.before_readiness_consistency_'+time.strftime('%Y%m%d_%H%M%S'));p.write_text(s)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Status consistency updated; no motion or limit changes')
