from pathlib import Path
import urllib.request,json,shutil,time,subprocess
s=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=5));t=s['telemetry']
assert not t.get('busy') and not t.get('holding') and not t.get('controller_active') and not s.get('saved_pose',{}).get('active'),'Arm busy'
roots=['/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector','/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector']
stamp=time.strftime('%Y%m%d_%H%M%S')
for root in roots:
 p=Path(root)/'arm_bridge.py';shutil.copy2(p,str(p)+'.before_jog_fix_'+stamp)
 shutil.copy2('/tmp/arm_bridge_jog_fixed.py',p)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Startup crash fix deployed')
