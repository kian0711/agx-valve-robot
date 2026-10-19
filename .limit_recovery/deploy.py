import json,hashlib,shutil,time,subprocess,urllib.request
from pathlib import Path
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector');src=root/'valve_detector';dst=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector');stage=Path('/tmp/limit_recovery_patch')
for n,h in json.loads((stage/'manifest.json').read_text()).items():assert hashlib.sha256((src/n).read_bytes()).hexdigest()==h,('changed',n)
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4));assert not any(a['telemetry'].get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active')
for n in ['web_arm.py','saved_pose.py','web_camera_valve.py','arm_ui.py','limit_recovery.py']:
 for d in [src,dst]:
  p=d/n
  if p.exists():shutil.copy2(p,str(p)+'.before_limit_recovery_'+time.strftime('%Y%m%d_%H%M%S'))
  shutil.copy2(stage/n,p)
shutil.copy2(stage/'test_limit_recovery.py',root/'test/test_limit_recovery.py')
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Automatic bounded recovery deployed')
