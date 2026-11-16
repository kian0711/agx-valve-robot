import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from arm_driver_maintenance import DriverMaintenanceHold


def fixture_state(tmp_path):
    state=tmp_path/'boot-home-state.json'
    original=json.dumps(dict(boot_id='this-boot',phase='ready',message='previous verification',voice={'attempted':True})).encode()
    state.write_bytes(original)
    hold=DriverMaintenanceHold(tmp_path,'this-boot');joints={f'joint{i}':0.1*i for i in range(1,8)}
    return hold,joints,state,original


def test_expected_offline_gate_is_restored_only_at_same_pose_and_boot(tmp_path):
    h,q,state,original=fixture_state(tmp_path);h.begin(q)
    assert json.loads(h.hold.read_text())['boot_id']=='this-boot'
    state.write_text(json.dumps(dict(boot_id='this-boot',phase='waiting',message='机械臂离线，等待重新上电后回位核验')))
    assert h.finish(q,'this-boot',fresh=True,error=0,idle=True) is True
    assert state.read_bytes()==original and not h.hold.exists()


@pytest.mark.parametrize('case',['pose','boot','stale','fault','active','foreign_hold','foreign_gate'])
def test_unknown_state_keeps_auto_homing_paused(tmp_path,case):
    h,q,state,_=fixture_state(tmp_path);h.begin(q);args=dict(boot_id='this-boot',fresh=True,error=0,idle=True)
    if case=='pose':q['joint1']+=.002
    if case=='boot':args['boot_id']='other-boot'
    if case=='stale':args['fresh']=False
    if case=='fault':args['error']=1
    if case=='active':args['idle']=False
    if case=='foreign_hold':h.hold.write_text(json.dumps(dict(boot_id='this-boot',owner='other')))
    if case=='foreign_gate':state.write_text(json.dumps(dict(boot_id='this-boot',phase='homing')))
    before=state.read_bytes()
    with pytest.raises(ValueError):h.finish(q,**args)
    assert state.read_bytes()==before and h.hold.exists()


def test_existing_hold_is_never_overwritten(tmp_path):
    h,q,_,_=fixture_state(tmp_path);h.hold.write_text('user maintenance')
    with pytest.raises(FileExistsError):h.begin(q)
    assert h.hold.read_text()=='user maintenance'


def test_older_boot_marker_is_preserved_and_restored_byte_for_byte(tmp_path):
    h,q,state,_=fixture_state(tmp_path)
    original=b'{"boot_id":"older-boot", "reason":"user marker"}\n';h.hold.write_bytes(original);h.hold.chmod(0o640)
    h.begin(q,preserve_stale=True)
    assert json.loads(h.hold.read_text())['boot_id']=='this-boot'
    assert h.stale_backup.read_bytes()==original
    h.finish(q,'this-boot',fresh=True,error=0,idle=True)
    assert h.hold.read_bytes()==original and h.hold.stat().st_mode & 0o777==0o640
    assert not h.stale_backup.exists()


def test_current_boot_marker_is_refused_even_with_stale_support(tmp_path):
    h,q,state,_=fixture_state(tmp_path);original=b'{"boot_id":"this-boot","owner":"user"}'
    h.hold.write_bytes(original)
    with pytest.raises(FileExistsError):h.begin(q,preserve_stale=True)
    assert h.hold.read_bytes()==original


def test_stale_restore_does_not_overwrite_concurrent_maintenance(tmp_path):
    h,q,state,_=fixture_state(tmp_path);h.hold.write_text('{"boot_id":"older-boot"}');h.begin(q,preserve_stale=True)
    h.hold.write_text('{"boot_id":"this-boot","owner":"other"}');current=h.hold.read_bytes()
    with pytest.raises(ValueError):h.finish(q,'this-boot',fresh=True,error=0,idle=True)
    assert h.hold.read_bytes()==current and h.stale_backup.exists()


def test_stale_backup_survives_failed_pose_verification(tmp_path):
    h,q,state,_=fixture_state(tmp_path);original=b'{"boot_id":"older-boot"}';h.hold.write_bytes(original);h.begin(q,preserve_stale=True)
    q['joint2']+=.01
    with pytest.raises(ValueError):h.finish(q,'this-boot',fresh=True,error=0,idle=True)
    assert h.stale_backup.read_bytes()==original and json.loads(h.hold.read_text())['boot_id']=='this-boot'
