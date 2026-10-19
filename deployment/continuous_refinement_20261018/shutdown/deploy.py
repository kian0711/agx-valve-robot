from pathlib import Path
import hashlib,shutil,time,json,subprocess,urllib.request
src=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/web_camera_valve.py');dst=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector/web_camera_valve.py')
assert hashlib.sha256(src.read_bytes()).hexdigest()==Path('/tmp/web_shutdown_candidate.sha').read_text(),'Source changed; do not overwrite'
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4));assert not any(a['telemetry'].get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active'),'Arm busy'
for p in [src,dst]:
 shutil.copy2(p,str(p)+'.before_orderly_shutdown_'+time.strftime('%Y%m%d_%H%M%S'));shutil.copy2('/tmp/web_shutdown_candidate.py',p)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Orderly shutdown handling deployed; hold/release semantics unchanged')
