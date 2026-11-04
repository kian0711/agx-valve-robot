"""Deploy presentation assets only, with an idle guard and rollback copies."""
import hashlib,json,shutil,subprocess,time
from pathlib import Path
from urllib.request import urlopen

stage=Path(__file__).resolve().parent
root=Path('/home/dog/agx_arm_accept_20261020')
manifest=json.loads((stage/'manifest.json').read_text())
backup=Path('/home/dog/ui-backups')/time.strftime('%Y%m%d-%H%M%S')
def get(route):
    with urlopen('http://127.0.0.1:8082/api/'+route,timeout=8) as response:
        data=json.load(response)
    if data.get('ok') is False: raise RuntimeError('State unavailable: '+route)
    return data.get('data',data)
def idle():
    jobs=get('dog-ops/jobs')
    if not isinstance(jobs,list) or any(j.get('phase') not in ('ready','done','failed','cancelled') for j in jobs):
        raise RuntimeError('Active or unknown task; deployment aborted')
    queue=get('dog-ops/queue')
    if queue.get('state') not in (None,'idle','stopped','done','failed','cancelled'):
        raise RuntimeError('Queue not idle; deployment aborted')
    arm=get('arm/status'); telemetry=arm.get('telemetry') or {}
    if not telemetry.get('fresh') or arm.get('saved_pose',{}).get('active') or arm.get('servo_driver_active') or any(telemetry.get(k) for k in ('busy','holding','controller_active','stop_pending')):
        raise RuntimeError('Arm active or telemetry unavailable; deployment aborted')
    if get('dog-ops/recovery').get('active'):
        raise RuntimeError('Recovery active; deployment aborted')
    if get('dog-ops/state').get('nav_serial',{}).get('active') is not False:
        raise RuntimeError('Navigation active or unknown; deployment aborted')
    print('Idle guard passed',flush=True)

targets=[]
for row in manifest:
    relative=row['path'];source=root/'src/agx_arm_ros/src/agx_studio_web'/relative
    installed=(root/'install/agx_studio_web/share/agx_studio_web'/relative if relative.startswith('static/') else root/'build/agx_studio_web'/relative).resolve()
    payload=(stage/row['file']).read_bytes()
    if hashlib.sha256(payload).hexdigest()!=row['after']:raise RuntimeError('Upload checksum mismatch')
    if relative.endswith('.py'):compile(payload,relative,'exec')
    for target in dict.fromkeys([source.resolve(),installed]):
        if hashlib.sha256(target.read_bytes()).hexdigest()!=row['before']:raise RuntimeError('Source changed since review: '+str(target))
        targets.append((target,payload))
idle()
backup.mkdir(parents=True)
for i,(target,_) in enumerate(targets):shutil.copy2(target,backup/str(i))
(backup/'targets.json').write_text(json.dumps([str(t) for t,_ in targets],indent=2))
try:
    idle()
    for target,payload in targets:target.write_bytes(payload)
    idle()
except Exception:
    for i,(target,_) in enumerate(targets):shutil.copyfile(backup/str(i),target)
    raise
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
for attempt in range(15):
    try:
        for route in ('/dog-ops','/studio','/hm-motor','/network'):
            with urlopen('http://127.0.0.1:8082'+route,timeout=5) as response:html=response.read().decode()
            assert 'Product console presentation' in html and 'brand-mark' in html,route
        break
    except Exception:
        if attempt==14:raise
        time.sleep(1)
subprocess.run(['systemctl','--user','is-active','agx-web.service'],check=True)
print('PRODUCT_UI_DEPLOYED backup='+str(backup),flush=True)
