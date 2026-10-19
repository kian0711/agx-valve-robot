from pathlib import Path
import json,hashlib,shutil,time,subprocess,urllib.request
stage=Path('/tmp/jog_followup');base=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src');install=Path('/home/dog/agx_arm_ws/install')
manifest=json.loads((stage/'manifest.json').read_text());files=[]
for key,h in manifest.items():
 package='agx_arm_ctrl' if key.startswith('driver/') else 'valve_detector';name=key.split('/')[-1]
 source=base/package/package/name;target=install/package/'lib/python3.10/site-packages'/package/name
 assert hashlib.sha256(source.read_bytes()).hexdigest()==h,('Source changed',key)
 files.append((source,target,stage/name))
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4));assert a['telemetry'].get('fresh') and not any(a['telemetry'].get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active'),'Not idle'
assert not json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/chassis/direction',timeout=4)).get('active')
assert not json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/valve/workflow',timeout=4)).get('active')
stamp=time.strftime('%Y%m%d_%H%M%S')
for source,target,candidate in files:
 for p in [source,target]:shutil.copy2(p,str(p)+'.before_servo_followup_'+stamp);shutil.copy2(candidate,p)
subprocess.run(['systemctl','--user','restart','agx-arm-driver.service','agx-arm-planning.service','agx-arm-servo.service','agx-web.service'],check=True)
print('Follow-up fixes deployed. Original 20 ms Servo method retained. Backup suffix '+stamp)
