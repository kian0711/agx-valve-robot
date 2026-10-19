import json,hashlib,shutil,time,subprocess,urllib.request
from pathlib import Path
src=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector')
dst=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector')
candidate=Path('/tmp/agx_web_audit')
hashes=json.loads((candidate/'baseline.json').read_text(encoding='utf-8-sig'))
for name,digest in hashes.items():assert hashlib.sha256((src/'valve_detector'/name).read_bytes()).hexdigest()==digest,('Source changed',name)
def get(route):return json.load(urllib.request.urlopen('http://127.0.0.1:8082'+route,timeout=8))
a=get('/api/arm/status');t=a.get('telemetry',{})
assert not any(t.get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active'),'Arm busy'
assert not get('/api/chassis/direction').get('active'),'Chassis active'
assert not get('/api/valve/workflow').get('active'),'Workflow active'
q=get('/api/dog-ops/queue');assert q.get('ok') and q['data'].get('state') not in ('pre_retract','waiting_confirmation','running'),q
stamp=time.strftime('%Y%m%d_%H%M%S')
for name in hashes:
 for d in (src/'valve_detector',dst):shutil.copy2(d/name,d/(name+'.before_audit_'+stamp))
 shutil.copy2(candidate/'valve_detector'/name,src/'valve_detector'/name)
 if (src/'valve_detector'/name).resolve()!=(dst/name).resolve():shutil.copy2(candidate/'valve_detector'/name,dst/name)
for name in ('test_web_regressions.py','test_point_valve.py','test_xyz_move.py'):
 target=src/'test'/name
 if target.exists():shutil.copy2(target,str(target)+'.before_audit_'+stamp)
 shutil.copy2(candidate/'test'/name,target)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Deployed 4 modules and 3 test files. Backup suffix:',stamp)
