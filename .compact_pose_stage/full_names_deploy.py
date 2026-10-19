from pathlib import Path
import shutil,json,urllib.request,subprocess,time
src=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/compact_pose_ui.py')
dst=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector/compact_pose_ui.py')
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=10))
t=a.get('telemetry',{})
assert not t.get('busy') and not t.get('holding') and not t.get('controller_active') and not a.get('saved_pose',{}).get('active'),'Arm busy'
compile(Path('/tmp/compact_pose_full_names.py').read_text(),str(src),'exec')
shutil.copy2(src,str(src)+'.before_full_names_'+time.strftime('%Y%m%d_%H%M%S'))
shutil.copy2('/tmp/compact_pose_full_names.py',src)
if src.resolve()!=dst.resolve():shutil.copy2(src,dst)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Full button names deployed')
