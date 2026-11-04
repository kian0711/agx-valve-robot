"""Acceptance tools only: fake journal/API/systemctl, never construct robot nodes."""
import importlib.util
import json
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[5]
sys.path.insert(0,str(ROOT/'tools'))
import journal_evidence as journal
import field_snapshot_review as review
import field_snapshot_watch as watch
import collect_stop_chain as collector
import field_startup_gate as gate

BOOT='2cc66cc4-e476-449e-a910-ec62fea22018'

def row(message='startup'):
    return {'MESSAGE':message,'_BOOT_ID':BOOT.replace('-',''),'_UID':str(journal.os.getuid()),
        '__REALTIME_TIMESTAMP':'1792507993241466','__MONOTONIC_TIMESTAMP':'1000000','_SYSTEMD_USER_UNIT':'agx-web.service'}

@pytest.mark.parametrize('value',[BOOT,BOOT.replace('-',''),BOOT.upper()])
def test_boot_formats_normalize(value):assert journal.boot_id(value)==BOOT.replace('-','')

@pytest.mark.parametrize('value',['','garbage','-- No entries --'])
def test_invalid_boot_fails(value):
    with pytest.raises(journal.EvidenceError):journal.boot_id(value)

@pytest.mark.parametrize('raw',['','\n','-- No entries --','[]','{}'])
def test_empty_or_malformed_journal_immediate_error(raw):
    with pytest.raises(journal.EvidenceError):journal.parse_journal(raw,units=['agx-web.service'])

def test_journal_command_uses_normalized_boot(monkeypatch):
    calls=[]
    def run(args,**kwargs):
        calls.append(args);return type('R',(),{'stdout':json.dumps(row()),'stderr':'','returncode':0})()
    monkeypatch.setattr(journal.subprocess,'run',run)
    assert journal.read_journal(since='2026-10-20',boot=BOOT,units=['agx-web.service'])
    queries=[command for command in calls if '-F' not in command]
    assert queries and all('_BOOT_ID='+BOOT.replace('-','') in command and '-b' in command for command in queries)

@pytest.mark.parametrize('field,value',[('_BOOT_ID','deadbeef'*4),('_UID','99999'),('__MONOTONIC_TIMESTAMP','invalid')])
def test_wrong_environment_or_timestamp_rejected(field,value):
    item=row();item[field]=value
    with pytest.raises(journal.EvidenceError):journal.parse_journal(json.dumps(item),boot=BOOT,uid=journal.os.getuid())

def test_empty_reviewer_fails_even_nonfinal():
    result=review.review([],{'stream_id':'test','event_total':0},final=False)
    assert not result['passed'] and 'journal evidence empty' in result['failures']

def test_watch_rejects_empty_before_review():
    with pytest.raises(journal.EvidenceError):watch.evaluate_sample([],{}, {'boot_id':BOOT,'services':['agx-web.service']})

def test_watch_real_journal_without_checkpoint_rejected():
    with pytest.raises(ValueError,match='checkpoint field missing'):watch.evaluate_sample([row()],{}, {'boot_id':BOOT,'services':['agx-web.service']})

def test_collector_rejects_empty_chain_and_malformed():
    for message in ['startup','STOP_CHAIN {broken','STOP_CHAIN {}']:
        with pytest.raises(ValueError):collector.collect([row(message)])

def test_chain_positive_validated():
    result=collector.collect([row('STOP_CHAIN '+json.dumps({'event':'feedback_standstill','monotonic_ns':1000000}))])
    assert result[0]['event']=='feedback_standstill'

def test_all_tools_positive_fixture():
    checkpoint={'stream_id':'test','event_total':0,'wall_ns':1792507995000000000,'monotonic_s':4.,'recording_failed':False,'stop_fault_reported':False}
    rows=[row('STOP_CHAIN '+json.dumps({'event':event,'monotonic_ns':stamp})) for event,stamp in [('planning_execution_started',1000000000),('feedback_standstill',3000000000)]]
    assert watch.evaluate_sample(rows,checkpoint,{'boot_id':BOOT,'services':['agx-web.service']},final=True)['passed']
    assert review.review(rows,checkpoint)['passed']
    assert len(collector.collect(rows))==2

def test_startup_never_accepts_less_than_sixty_seconds():
    with pytest.raises(ValueError):gate.observe({},'/fake','today',59)

def test_empty_acquisition_rolls_back_immediately_when_armed(tmp_path,monkeypatch):
    (tmp_path/'field-session.json').write_text(json.dumps({'phase':'prehome_wait_operator','started_at':'today'}))
    token=tmp_path/'web-token';token.write_text('test-token');token.chmod(0o600)
    plan={'boot_id':BOOT,'private_config':str(tmp_path),'services':[],'accept_root':'/accept'}
    (tmp_path/'switch-plan.json').write_text(json.dumps(plan))
    monkeypatch.setattr(watch.Path,'read_text',lambda self,*a,**k: BOOT if str(self)=='/proc/sys/kernel/random/boot_id' else original(self,*a,**k))
    class Response:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def read(self,*a):
            import time
            return json.dumps({'snapshot_diagnostics':{'stream_id':'x','event_total':0,'wall_ns':time.time_ns(),'monotonic_s':time.monotonic()}}).encode()
    monkeypatch.setattr(watch.urllib.request,'urlopen',lambda *a,**k:Response())
    def empty(**kw):raise journal.EvidenceError('journal evidence empty')
    monkeypatch.setattr(watch,'read_journal',empty)
    calls=[];monkeypatch.setattr(watch,'rollback',lambda base,reason,execute:calls.append((reason,execute)))
    monkeypatch.setattr(sys,'argv',['watch','--plan',str(tmp_path/'switch-plan.json'),'--armed'])
    assert watch.main()==2 and calls==[('journal evidence empty',True)]

original=Path.read_text


def test_startup_empty_evidence_blocks_at_first_sample(monkeypatch):
    monkeypatch.setattr(gate,'service_states',lambda *a:{'agx-web.service':{'MainPID':'1','NRestarts':'0'}})
    def empty(**kw):raise journal.EvidenceError('journal evidence empty')
    monkeypatch.setattr(gate,'read_journal',empty)
    with pytest.raises(journal.EvidenceError,match='empty'):
        gate.observe({'services':['agx-web.service'],'boot_id':BOOT},'/fake','2026-10-20')


def test_checkpoint_missing_timestamps_is_not_accepted():
    checkpoint={'stream_id':'test','event_total':0,'recording_failed':False,'stop_fault_reported':False}
    with pytest.raises(ValueError,match='wall_ns'):
        watch.evaluate_sample([row()],checkpoint,{'boot_id':BOOT,'services':['agx-web.service']})


def test_explicit_unit_system_journal_and_immediate_persistence(tmp_path,monkeypatch):
    calls=[]
    def run(args,**kw):
        calls.append(args);return type('R',(),{'stdout':json.dumps(row()),'stderr':'warning retained','returncode':0})()
    monkeypatch.setattr(journal.subprocess,'run',run)
    values=journal.read_journal(boot=BOOT,units=['agx-web.service'],capture_dir=tmp_path,include_tasks=False,require_each=True)
    assert values and len(calls)==1
    assert calls[0][1:4]==['_SYSTEMD_USER_UNIT=agx-web.service','_BOOT_ID='+BOOT.replace('-',''),'-b']
    assert '--user' not in calls[0]
    assert json.loads(next(tmp_path.glob('*.stdout')).read_text())['MESSAGE']=='startup'
    assert next(tmp_path.glob('*.stderr')).read_text()=='warning retained'
    assert next(tmp_path.glob('*.command.json')).is_file()


@pytest.mark.parametrize('code',[0,1])
def test_empty_command_reports_exact_command_and_stderr_and_saves_it(tmp_path,monkeypatch,code):
    monkeypatch.setattr(journal.subprocess,'run',lambda *a,**k:type('R',(),{'stdout':'','stderr':'No journal files were found','returncode':code})())
    with pytest.raises(journal.EvidenceError) as failure:
        journal.read_journal(boot=BOOT,units=['agx-web.service'],capture_dir=tmp_path,include_tasks=False,require_each=True)
    assert '_SYSTEMD_USER_UNIT=agx-web.service' in str(failure.value)
    assert 'No journal files were found' in str(failure.value)
    assert next(tmp_path.glob('*.stdout')).read_text()==''
    assert next(tmp_path.glob('*.stderr')).read_text()=='No journal files were found'


@pytest.mark.parametrize('operation',['direct','main_with_blocked'])
def test_P0_rollback_does_not_depend_on_any_evidence(tmp_path,monkeypatch,operation):
    import importlib.util
    folder=tmp_path/'prepared';folder.mkdir()
    (folder/'switch-plan.json').write_text(json.dumps({'accept_root':'/accept','services':['agx-web.service'],'target':'agx-studio.target','targets':[],'original_absent_dirs':[]}))
    for name in ['BLOCKED.json','PREPARED.json','systemd-state-before.json','MANIFEST.json']:
        (folder/name).write_text('corrupt evidence deliberately')
    script=folder/'accept-control.py';script.write_text((ROOT/'tools/field_accept_control.py').read_text())
    spec=importlib.util.spec_from_file_location('isolated_accept_control',script);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.RUN=folder/'run';module.RUN.mkdir();module.EXECUTE=True
    module.USER_UNITS=tmp_path/'user-units'
    backup=folder/'restore-root/home/dog/.config/systemd/user';backup.mkdir(parents=True);(backup/'agx-web.service').write_text('[Service]')
    invoked=[]
    monkeypatch.setattr(module,'command',lambda *args:invoked.append(tuple(str(x) for x in args)))
    def forbidden(*a,**k):raise AssertionError('evidence must not gate rollback')
    for name in ['read','digest','snapshot','live_unchanged','verify_services','verify_paths','preflight','tree_fingerprint']:
        monkeypatch.setattr(module,name,forbidden)
    if operation=='direct':module.rollback()
    else:
        monkeypatch.setattr(sys,'argv',['accept-control','rollback','--execute','--field-ready']);module.main()
    assert ('systemctl','--user','stop','agx-*','hm-motor.service') in invoked
    assert ('systemctl','--user','daemon-reload') in invoked
    assert ('systemctl','--user','start','agx-web.service','agx-studio.target') in invoked
    assert any(x[:2]==('cp','-a') for x in invoked)
    result=json.loads((module.RUN/'result.json').read_text())
    assert result['live_launch_requested'] and result['health_verification'].startswith('independent')


def test_oneshot_discovery_keeps_unloaded_units(tmp_path,monkeypatch):
    calls=[]
    def run(args,**kw):
        calls.append(args)
        if '-F' in args:
            assert args==['journalctl','-b','-F','_SYSTEMD_USER_UNIT','--no-pager']
            raw='agx-return-initial-pose@abc.service\n'
        else:
            unit=args[1].split('=',1)[1];item=row();item['_SYSTEMD_USER_UNIT']=unit;raw=json.dumps(item)
        return type('R',(),{'stdout':raw,'stderr':'','returncode':0})()
    monkeypatch.setattr(journal.subprocess,'run',run)
    rows=journal.read_journal(boot=BOOT,units=['agx-web.service'],capture_dir=tmp_path)
    assert len(rows)==2
    assert any('_SYSTEMD_USER_UNIT=agx-return-initial-pose@abc.service' in command for command in calls)
