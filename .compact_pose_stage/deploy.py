from pathlib import Path
import shutil,json,urllib.request,time,subprocess
src=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector')
dst=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector')
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status'))
t=a.get('telemetry',{})
assert not t.get('busy') and not t.get('holding') and not t.get('controller_active') and not a.get('saved_pose',{}).get('active'),'Arm busy; postpone restart'
stamp=time.strftime('%Y%m%d_%H%M%S')
for directory in (src,dst):
 p=directory/'arm_ui.py'
 shutil.copy2(p,directory/('arm_ui.py.before_compact_'+stamp))
shutil.copy2('/tmp/arm_ui_compact_candidate.py',src/'arm_ui.py')
for name in ('arm_ui.py','compact_pose_ui.py'):
 if (src/name).resolve()!=(dst/name).resolve():shutil.copy2(src/name,dst/name)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Updated source and installed UI; restarted agx-web only; backup suffix '+stamp)
