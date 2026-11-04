#!/usr/bin/env python3
"""Prepared acceptance switch; default is print-only, never launch robot nodes here."""
from pathlib import Path
import argparse,datetime,hashlib,json,os,shlex,shutil,subprocess,sys,time
BASE=Path(__file__).resolve().parent
PLAN=json.loads((BASE/'switch-plan.json').read_text())
ACCEPT=Path(PLAN['accept_root'])
LIVE=Path('/home/dog/agx_arm_ws')
USER_UNITS=Path('/home/dog/.config/systemd/user')
EXECUTE=False
SERVICE_CHECK_SINCE=''
RUN=BASE/'runs'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S')

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def read(*args):return subprocess.check_output(args,text=True)

def command(*args):
    args=[str(x) for x in args]
    print(('[EXECUTE] ' if EXECUTE else '[DRY-RUN] ')+shlex.join(args),flush=True)
    if EXECUTE:subprocess.run(args,check=True)

def live_unchanged():
    baseline=json.loads((BASE/'live-baseline.json').read_text())
    assert read('git','-C',str(LIVE),'rev-parse','HEAD').strip()==baseline['head'],'live HEAD drift'
    assert read('git','-C',str(LIVE),'status','--porcelain=v1','-uall')==baseline['status'],'live status drift'
    for name,item in baseline['files'].items():
        p=LIVE/name
        assert digest(p)==item['sha256'] and p.stat().st_mtime_ns==item['mtime_ns'],'live WIP drift: '+name
    p=Path(read('git','-C',str(LIVE),'rev-parse','--git-path','index').strip())
    if not p.is_absolute():p=LIVE/p
    assert digest(p)==baseline['index_sha256'],'live index drift'

def tree_fingerprint(root):
    result={}
    for p in sorted(Path(root).rglob('*')):
        if p.is_symlink():value={'link':os.readlink(p)}
        elif p.is_file():value={'sha256':digest(p)}
        elif p.is_dir():continue
        else:raise RuntimeError('unsupported file type '+str(p))
        value['mode']=p.lstat().st_mode&0o777
        result[str(p.relative_to(root))]=value
    return result

def installed_fingerprint(root):
    values={}
    for folder,dirs,files in os.walk(root,followlinks=True):
        for name in files:
            p=Path(folder)/name
            values[str(p.relative_to(root))]={'sha256':digest(p),'mode':p.stat().st_mode&0o777,'uid':p.stat().st_uid}
    return values

def services_unchanged():
    before=json.loads((BASE/'systemd-state-before.json').read_text())
    for unit,expected in before.items():
        current=dict(x.split('=',1) for x in read('systemctl','--user','show',unit,'--property=MainPID,NRestarts,ActiveState,ExecMainStartTimestampMonotonic').splitlines() if '=' in x)
        for key,value in current.items():assert value==expected.get(key),'running service baseline drift: '+unit+' '+key

def preflight():
    assert not (BASE/"BLOCKED.json").exists(), "Preparation blocked by live drift; baseline review required"
    ready=json.loads((BASE/'PREPARED.json').read_text())
    for name,expected in ready['sealed_files'].items():assert digest(name)==expected,'prepared artifact drift: '+name
    assert Path('/proc/sys/kernel/random/boot_id').read_text().strip()==PLAN['boot_id'],'host rebooted; prepare again'
    sys.path.insert(0,str(ACCEPT/'tools'))
    from field_environment import check
    from datetime import timedelta
    check(PLAN,(datetime.datetime.now()-timedelta(hours=24)).strftime('%Y-%m-%d %H:%M:%S'),BASE/'journal-captures'/'preflight')
    live_unchanged()
    services_unchanged()
    assert installed_fingerprint(LIVE/'install')==json.loads((BASE/'live-install-fingerprint.json').read_text()),'live install changed after backup'
    assert read('git','-C',str(ACCEPT),'rev-parse','HEAD').strip()==PLAN['candidate'],'accept HEAD drift'
    changed=set(read('git','-C',str(ACCEPT),'diff','--name-only').splitlines())
    assert changed <= {'docs/integration/field-acceptance-20261020.md'},'tracked acceptance code changed'
    assert not read('git','-C',str(ACCEPT),'diff','--cached','--name-only'),'accept index changed'
    for name,expected in PLAN['external_runtime'].items():assert digest(name)==expected,'external runtime drift: '+name
    for item in PLAN['targets']:
        p=Path(item['target'])
        assert (p.exists() or p.is_symlink())==item['existed'],'unit target drift: '+str(p)
        if item['existed']:assert digest(p)==item['original_sha256'],'original unit changed'
    baseline=json.loads((BASE/'unit-files-fingerprint.json').read_text())
    assert tree_fingerprint(USER_UNITS)==baseline,'user unit files changed after preparation'
    for item in json.loads((BASE/'MANIFEST.json').read_text())['archives']:
        assert digest(BASE/item['file'])==item['sha256'],'backup integrity failure'
    for p in [Path(PLAN['private_config'])/'mode.yaml',Path(PLAN['private_config'])/'web-token',Path(PLAN['private_credentials'])]:
        assert not p.is_symlink() and p.stat().st_uid==os.getuid() and p.stat().st_mode&0o777==0o600,'private permissions invalid'
    assert (ACCEPT/'install/setup.bash').is_file()
    assert installed_fingerprint(ACCEPT/'install')==json.loads((BASE/'accept-install-fingerprint.json').read_text()),'accept install changed after preparation'
    import yaml
    assert yaml.safe_load((ACCEPT/'deploy/config/site.yaml').read_text())['arm']['effector_type']=='none', 'site effector drift'
    assert yaml.safe_load((ACCEPT/'install/agx_studio_common/share/agx_studio_common/config/site.yaml').read_text())['arm']['effector_type']=='none', 'installed effector drift'
    assert yaml.safe_load((Path(PLAN['private_config'])/'mode.yaml').read_text())['mode']=='production', 'mode drift'
    assert tree_fingerprint('/home/dog/.config/agx-studio')==tree_fingerprint(BASE/'restore-root/home/dog/.config/agx-studio'), 'live configuration changed after current-boot backup'
    print('Preflight verified: fixed code, backups, runtime references, private modes and original live state',flush=True)

def snapshot(label):
    print('# capture service state: '+label,flush=True)
    if EXECUTE:
        values={u:dict(x.split('=',1) for x in read('systemctl','--user','show',u,'--property=Id,ActiveState,SubState,NRestarts,MainPID,FragmentPath,DropInPaths').splitlines() if '=' in x) for u in PLAN['services']+[PLAN['target']]}
        (RUN/(label+'.json')).write_text(json.dumps(values,indent=2)+'\n')

def stop_all():command('systemctl','--user','stop','agx-*','hm-motor.service')
def start_all():
    global SERVICE_CHECK_SINCE
    SERVICE_CHECK_SINCE=datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    command('systemctl','--user','start',*PLAN['services'],PLAN['target'])

def verify_services(strict_zero):
    names=PLAN['services']+[PLAN['target']]
    required=float(PLAN.get('stability_seconds',60))
    if not EXECUTE:
        command('systemctl','--user','show',*names,'--property=Id,ActiveState,SubState,NRestarts,MainPID')
        print('# require continuously active for at least '+str(required)+'s; '+('NRestarts=0' if strict_zero else 'restart counters stable, history preserved')+'; fixed MainPIDs; planning journal without NameError/traceback')
        return
    sys.path.insert(0,str(ACCEPT/'tools'))
    from field_startup_gate import observe
    result=observe(PLAN,str(ACCEPT) if strict_zero else str(LIVE),
        SERVICE_CHECK_SINCE or datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        seconds=required,output=RUN/'startup-gate.json',zero=strict_zero)
    target_state=read('systemctl','--user','is-active',PLAN['target']).strip()
    if target_state!='active':raise RuntimeError('service target not active')
    snapshot('verified')
    print('Verified nonempty journal and continuous startup stability >= '+str(required)+'s',flush=True)


def verify_paths(accept):
    if not EXECUTE:
        print('# verify effective ExecStart points to '+(str(ACCEPT) if accept else str(LIVE)))
        return
    for unit in PLAN['services']:
        text=read('systemctl','--user','show',unit,'--property=ExecStart')
        expected=str(ACCEPT) if accept else str(LIVE)
        assert expected in text,'unexpected service executable: '+unit
        if not accept:assert str(ACCEPT) not in text,'accept override remains: '+unit

def restore_units():
    for entry in reversed(PLAN['targets']):
        target=Path(entry['target']);saved=RUN/'removed-units'/target.relative_to(USER_UNITS)
        if not EXECUTE or target.exists() or target.is_symlink():
            command('mkdir','-p',saved.parent)
            command('mv','--',target,saved)
        if entry['existed']:
            command('mkdir','-p',target.parent)
            command('cp','-a','--',entry['backup'],target)
    original=BASE/'restore-root/home/dog/.config/systemd/user'
    # Restore approved unit files directly from backup, not from diagnostic state snapshots.
    for source in sorted(original.rglob('*')):
        if source.is_dir() and not source.is_symlink():continue
        target=USER_UNITS/source.relative_to(original)
        command('mkdir','-p',target.parent)
        command('cp','-a','--',source,target)
    for name in PLAN['original_absent_dirs']:
        p=Path(name)
        if not EXECUTE or (p.is_dir() and not any(p.iterdir())):
            destination=RUN/'removed-empty-dirs'/p.name
            command('mkdir','-p',destination.parent)
            command('mv','--',p,destination)

def restore_config():
    source=BASE/'restore-root/home/dog/.config/agx-studio'
    target=Path('/home/dog/.config/agx-studio')
    # Always restore the approved snapshot; no fingerprint/status/journal prerequisite.
    if not EXECUTE or target.exists():command('mv','--',target,RUN/'original-config-before-restore')
    command('cp','-a','--',source,target)


def rollback():
    command('mkdir','-p',RUN)
    stop_all()
    restore_units()
    restore_config()
    command('systemctl','--user','daemon-reload')
    start_all()
    # No journal, manifest, git, API, NRestarts, PID or telemetry verification here.
    # A separate read-only observer can report restoration health but cannot undo rollback.
    if EXECUTE:
        (RUN/'result.json').write_text(json.dumps({'operation':'rollback','live_launch_requested':True,
            'requested_head':'ddc78c7','wip_files_expected':9,'health_verification':'independent; not a rollback prerequisite',
            'formal_install_modified':False},indent=2)+'\n')
    print('# Original live restore/start commands completed; health is checked independently',flush=True)


def switch():
    print('# after successful startup gate, start exact snapshot observer; any failure rolls back')
    print('# preflight: require PREPARED.json, fixed candidate from sealed switch-plan, original live ddc78c7 + 9 WIP, verified backup hashes')
    if EXECUTE:preflight()
    command('mkdir','-p',RUN)
    snapshot('before-switch')
    try:
        stop_all()
        for item in PLAN['targets']:
            target=Path(item['target'])
            command('mkdir','-p',target.parent)
            command('install','-m','0644','--',item['staged'],target)
        command('install','-m','0600','--',BASE/'production-mode.yaml',Path(PLAN['private_config'])/'mode.yaml')
        command('systemctl','--user','daemon-reload')
        start_all()
        verify_services(True);verify_paths(True)
        if EXECUTE:
            live_unchanged()
            (RUN/'result.json').write_text(json.dumps({'running':'acceptance','head':PLAN['candidate'],'mode':'production','auto_homing':'paused, operator action required'},indent=2)+'\n')
            session={'candidate':PLAN['candidate'],'phase':'prehome_wait_operator',
                     'started_at':SERVICE_CHECK_SINCE,'S1':'explicit user confirmation required',
                     'groups':['S'],'rollback_after_S':False, 'after_all_S_pass':'hold candidate and report; await user decision'}
            (BASE/'field-session.json').write_text(json.dumps(session,indent=2)+'\n')
            with (BASE/'snapshot-watch.log').open('a') as log:
                child=subprocess.Popen(['bash',str(BASE/'snapshot-watch.sh'),'--armed'],
                                       stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            (BASE/'snapshot-watch-pid.json').write_text(json.dumps({'pid':child.pid})+'\n')

    except Exception:
        if EXECUTE:
            print('Switch failed; rolling back immediately',file=sys.stderr,flush=True)
            rollback()
        raise

def main():
    global EXECUTE
    parser=argparse.ArgumentParser()
    parser.add_argument('operation',choices=['switch','rollback'])
    flags=parser.add_mutually_exclusive_group()
    flags.add_argument('--dry-run',action='store_true')
    flags.add_argument('--execute',action='store_true')
    parser.add_argument('--field-ready',action='store_true')
    args=parser.parse_args()
    if args.execute and not args.field_ready:parser.error('execution requires explicit field-ready acknowledgement and an operator at E-stop')
    EXECUTE=args.execute
    os.umask(0o077)
    print('# '+args.operation+' mode='+('EXECUTE' if EXECUTE else 'DRY-RUN')+'; no CAN commands in this script')
    if (BASE/'BLOCKED.json').exists():print('# BLOCKED: live baseline changed; review required before actual switch')
    if args.operation=='switch':switch()
    else:rollback()

if __name__=='__main__':main()
