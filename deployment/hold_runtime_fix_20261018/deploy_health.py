from pathlib import Path
import json,hashlib,shutil,subprocess,time,urllib.request
stage=Path('/tmp/hold_health_fix');src=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');dst=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector');manifest=json.loads((stage/'manifest.json').read_text())
for n,h in manifest.items():assert hashlib.sha256((src/n).read_bytes()).hexdigest()==h,('Source changed',n)
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4));assert a['telemetry'].get('fresh') and not any(a['telemetry'].get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active'),'Not stopped'
for n in manifest:
 for d in [src,dst]:
  p=d/n;shutil.copy2(p,str(p)+'.before_driver_health_'+time.strftime('%Y%m%d_%H%M%S'));shutil.copy2(stage/n,p)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Health/status correction deployed; no enable, reset, recovery or movement sent')
