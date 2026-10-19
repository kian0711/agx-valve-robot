from pathlib import Path
import hashlib,shutil,time,json,urllib.request,subprocess
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');installed=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector')
assert hashlib.sha256((root/'continuous_jog.py').read_bytes()).hexdigest()==Path('/tmp/continuous_refined.sha').read_text(),'Source changed; refuse overwrite'
def status():return json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4))
a=status();t=a['telemetry'];assert t.get('fresh') and not any(t.get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active'),'Arm not idle'
assert not json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/valve/workflow',timeout=4)).get('active'),'Workflow active'
assert not json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/chassis/direction',timeout=4)).get('active'),'Chassis active'
was_enabled=a.get('enabled_result') is True
stamp=time.strftime('%Y%m%d_%H%M%S')
for name,temp in [('continuous_jog.py','/tmp/continuous_refined.py'),('continuous_speed.py','/tmp/continuous_speed.py')]:
 for d in [root,installed]:
  p=d/name
  if p.exists():shutil.copy2(p,str(p)+'.before_directional_slowdown_'+stamp)
  shutil.copy2(temp,p)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
for _ in range(30):
 try:
  s=status()
  if s['telemetry'].get('fresh') and s.get('enable_service'):break
 except Exception:pass
 time.sleep(.5)
if was_enabled and s.get('control_mode_fresh') and s.get('control_mode')==1 and not s['telemetry'].get('error'):
 request=urllib.request.Request('http://127.0.0.1:8082/api/arm',data=json.dumps({'cmd':'enable','client':'continuous-refinement-restore'}).encode(),headers={'Content-Type':'application/json'})
 print('Prior enabled state restoration:',json.load(urllib.request.urlopen(request,timeout=4)),flush=True)
print('Deployed existing Servo method refinement; backup suffix '+stamp,flush=True)
