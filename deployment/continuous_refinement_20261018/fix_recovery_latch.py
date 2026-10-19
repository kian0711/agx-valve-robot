from pathlib import Path
import shutil,time,urllib.request,json,subprocess
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');dest=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector')
changes={}
p=root/'web_arm.py';s=p.read_text();a="self.limit_recovery.get('phase') not in ('planning','executing','verifying','failed')";assert s.count(a)==1;s=s.replace(a,"self.limit_recovery.get('phase') not in ('planning','executing','verifying')",1);changes[p.name]=s
p=root/'arm_ui.py';s=p.read_text();a="if(s.jog_reason?.includes('起点超限')||s.limit_recovery?.phase==='failed')throw Error";b="if(!s.execution_ready&&(s.jog_reason?.includes('起点超限')||s.limit_recovery?.phase==='failed'))throw Error";assert s.count(a)==1;s=s.replace(a,b,1);changes[p.name]=s
for n,s in changes.items():compile(s,n,'exec')
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4));assert not any(a['telemetry'].get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active')
was_enabled=a.get('enabled_result') is True
for n,s in changes.items():
 for d in [root,dest]:
  p=d/n;shutil.copy2(p,str(p)+'.before_recovery_latch_'+time.strftime('%Y%m%d_%H%M%S'));p.write_text(s)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
for _ in range(25):
 try:
  a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=2))
  if a['telemetry'].get('fresh') and a.get('enable_service'):break
 except Exception:pass
 time.sleep(.5)
if was_enabled and a.get('control_mode')==1 and not a['telemetry'].get('error'):
 r=urllib.request.Request('http://127.0.0.1:8082/api/arm',data=json.dumps({'cmd':'enable','client':'continuous-refinement-restore'}).encode(),headers={'Content-Type':'application/json'});print(json.load(urllib.request.urlopen(r,timeout=3)))
print('Historical recovery failure no longer overrides valid present-state readiness')
