"""Deploy a verified source change only while the control application is idle."""
import hashlib,json,os,subprocess,time,urllib.request
from pathlib import Path

ROOT=Path('/home/dog/agx_arm_accept_20261020')
DATA=json.loads(Path('/tmp/motor-panel-fix-deploy.json').read_text())
BACKUP=Path('/home/dog/ui-backups')/('motor-panel-fix-'+time.strftime('%Y%m%d-%H%M%S'))
def get(path):
    with urllib.request.urlopen('http://127.0.0.1:8082'+path,timeout=8) as response:
        return json.load(response)
def idle():
    a=get('/api/arm/status');t=a.get('telemetry') or {}
    assert t.get('fresh') is True and not any(t.get(k) for k in ('busy','holding','stop_pending')), 'Arm telemetry not idle'
    assert a.get('boot_home',{}).get('ready') is True, 'Boot gate not ready'
    # 'continuous' is a constant capability flag in WebArm.snapshot, not motion.
    assert not any(a.get(k) for k in ('teach_active','teach_pending','teach_recovering','servo_driver_active')), 'Arm operation pending'
    assert not a.get('saved_pose',{}).get('active'), 'Saved pose active'
    assert a.get('xyz_operation',{}).get('phase') not in ('running','planning','executing'), 'XYZ active'
    assert get('/api/chassis/direction').get('active') is False, 'Direction active'
    assert get('/api/chassis/state').get('state',{}).get('nav_serial',{}).get('active') is False, 'Waypoint active'
    assert not get('/api/dog-ops/recovery').get('data',{}).get('active'), 'Recovery active'
    assert all(j.get('phase') in ('ready','done','failed','cancelled') for j in get('/api/dog-ops/jobs')['data']), 'Task active'
    assert get('/api/dog-ops/queue')['data'].get('state') not in ('running','pre_retract','waiting_confirmation'), 'Queue active'
def blob(raw):return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()

idle()
changes={}
for item in DATA['files']:
    target=(ROOT/item['path']).resolve()
    assert target.is_relative_to(ROOT), 'Path outside workspace'
    old=target.read_bytes() if target.exists() else None
    assert (blob(old) if old is not None else None)==item['expected'], 'Source changed: '+item['path']
    content=item['content'].encode('utf8')
    if target.suffix=='.py':compile(content,str(target),'exec')
    changes[target]=(old,content)
    installed = None
    if '/static/' in item['path']:
        package=item['path'].split('/')[3]
        installed=(ROOT/'install'/package/'share'/package/'static'/target.name).resolve()
    elif '/src/agx_arm_ros/src/' in '/'+item['path'] and target.suffix=='.py' and '/test/' not in item['path']:
        package=item['path'].split('/')[3]
        installed=(ROOT/'install'/package/'lib/python3.10/site-packages'/package/target.name).resolve()
    if installed is not None and target.suffix=='.py' and not installed.exists():
        links=list(installed.parent.parent.glob('*.egg-link'))
        assert any((Path(link.read_text().splitlines()[0])/package/target.name).resolve()==target for link in links), 'Missing installed module without verified source link'
        installed=None
    if installed is not None:
        assert installed.is_relative_to(ROOT)
        if installed!=target:
            previous=installed.read_bytes() if installed.exists() else None
            assert (blob(previous) if previous is not None else None)==item['expected'], 'Installed file differs: '+str(installed)
            changes[installed]=(previous,content)
BACKUP.mkdir(parents=True)
for target,(old,content) in changes.items():
    if old is not None:
        dest=BACKUP/target.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(old)
idle()
def write(target,raw):
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary=target.with_name(target.name+'.console-new')
    temporary.write_bytes(raw)
    if target.exists():os.chmod(temporary,target.stat().st_mode)
    temporary.replace(target)
try:
    for target,(_,content) in changes.items():write(target,content)
    subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
    for attempt in range(30):
        time.sleep(1)
        try:
            with urllib.request.urlopen('http://127.0.0.1:8082/hm-motor?embed=arm',timeout=8) as response:
                page=response.read().decode('utf8')
            if 'id="armMotorActions"' in page and 'main>#armMotorActions' in page:break
        except Exception:pass
    else:raise RuntimeError('New web endpoint did not become ready')
    for target,(_,content) in changes.items():assert target.read_bytes()==content
    (BACKUP/'release.json').write_text(json.dumps({'commit':DATA['commit'],'files':[str(p) for p in changes]},indent=2))
    print('DEPLOYED',DATA['commit'],'backup',BACKUP)
except Exception:
    for target,(old,_) in changes.items():
        if old is None:target.unlink(missing_ok=True)
        else:write(target,old)
    subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
    raise
