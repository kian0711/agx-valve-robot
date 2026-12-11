import math
import pytest
from agx_arm_bridge.gripper_stream import Stream, MAX_FORCE

def start(v=-20, width=30):
    s=Stream();s.command('a',1,v,width,100,5,10);return s

def test_continuous_targets_do_not_wait_for_arrival():
    s=start();w=30
    for n in range(1,10):
        t=10+n*.05;s.command('a',n+1,-20,w,100,5,t)
        target,f=s.tick(w,0,t)
        assert target < w and w-target <= 5 and f==MAX_FORCE
        w=target
    assert w == pytest.approx(21)

def test_neutral_holds_measured_width_without_finishing_lookahead():
    s=start();s.tick(30,0,10.05)
    assert s.command('a',2,0,29.6,100,5,10.1)==(29.6,1)
    assert not s.active and s.tick(29.6,0,10.2) is None

def grasp():
    s=start()
    for n in range(1,10):
        t=10+n*.05;s.command('a',n+1,-20,30,100,5,t);s.tick(30,3,t)
    assert s.contact
    return s

def test_contact_holds_force_and_target_on_neutral_and_timeout():
    for expired in (False,True):
        s=grasp();target=s.target
        frame=s.tick(30,3,11) if expired else s.command('a',11,0,30,100,5,10.5)
        assert frame==(target,3) and not s.active and s.contact

def test_open_releases_grasp_without_closing_jump():
    s=grasp();s.command('a',11,20,30,100,5,10.5)
    target,f=s.tick(30,0,10.5)
    assert not s.contact and target>=30 and f==1

def test_no_force_stall_is_not_declared_success():
    s=start()
    with pytest.raises(ValueError,match='未确认夹持力'):
        for n in range(1,30):
            t=10+n*.05;s.command('a',n+1,-20,30,100,5,t);s.tick(30,0,t)
    assert not s.contact

def test_disconnect_stops_and_old_session_cannot_resume():
    s=start();s.tick(30,0,10.05)
    assert s.tick(29.8,0,10.4)==(29.8,1)
    with pytest.raises(ValueError):s.command('a',2,-20,29.8,100,5,10.5)
    s.command('b',1,-20,29.8,100,5,10.5)
    assert s.active

def test_replay_competing_owner_invalid_values():
    for owner,seq,v,lead in [('a',1,1,5),('b',2,1,5),('a',2,21,5),('a',2,float('nan'),5),('a',2,1,6)]:
        s=start()
        with pytest.raises(ValueError):s.command(owner,seq,v,30,100,lead,10.1)

@pytest.mark.parametrize('v,width',[(20,100),(-20,0)])
def test_stroke_clamp(v,width):
    s=start(v,width);assert s.tick(width,0,10.05)[0]==width

def test_delayed_tick_cannot_catch_up_in_large_jump():
    s=start();s.command('a',2,-20,30,100,5,10.2)
    assert s.tick(30,0,10.2)[0]==pytest.approx(29)

from types import SimpleNamespace as NS
from unittest.mock import Mock
from agx_arm_bridge.gripper_stream import handle, tick

def node():
    status=NS(width=.03,force=0.)
    return NS(_healthy=Mock(),assert_limits_ready=Mock(),_gripper_ready=Mock(return_value=status),
              hold_active=False,busy=None,arm_action_active=False,gripper_action_active=False,
              teach_active=False,teach_pending=False,xyz_active=False,gripper_busy=False,
              status=NS(motion_status=0,ctrl_mode=1),joints=NS(velocity=[0.]*7),
              gripper_max_mm=100.,_send_gripper_can=Mock(),emit=Mock(),_hold_gripper=Mock())

def request(now=10):
    return dict(_gripper_received_at=now,client='a',seq=1,velocity_mm_s=-20,lead_mm=5)

def test_handler_refuses_stale_queued_command(monkeypatch):
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic',lambda:11)
    n=node()
    with pytest.raises(ValueError):handle(n,request())
    n._send_gripper_can.assert_not_called()

@pytest.mark.parametrize('field',['hold_active','busy','arm_action_active','gripper_action_active','teach_active','teach_pending','xyz_active','gripper_busy'])
def test_admission_cannot_interrupt_other_motion(monkeypatch,field):
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic',lambda:10)
    n=node();setattr(n,field,True)
    with pytest.raises(ValueError):handle(n,request())
    n._send_gripper_can.assert_not_called()

def test_fault_and_missing_feedback_use_existing_stop(monkeypatch):
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic',lambda:10)
    n=node();handle(n,request());n._gripper_ready.side_effect=ValueError('firmware protection')
    tick(n,10.05);n._hold_gripper.assert_called_once();n._send_gripper_can.assert_not_called()
    assert n.emit.call_args[0][0]['state']=='failed'

def test_lease_stop_bypasses_legacy_arrival_wait(monkeypatch):
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic',lambda:10)
    n=node();handle(n,request());tick(n,10.4)
    assert not n.gripper_busy
    n._send_gripper_can.assert_called_once_with(30.,1.)

def test_pump_rate_is_bounded():
    s=start();assert s.tick(30,0,10.01) is None
    assert s.tick(30,0,10.05) is not None
    assert s.tick(30,0,10.06) is None


def test_external_width_change_invalidates_old_grasp_target():
    s=grasp();s.command('a',11,0,30,100,5,10.5)
    s.command('b',1,-20,60,100,5,11)
    assert not s.contact and s.target==60
    target,force=s.tick(60,0,11.05)
    assert 55<=target<=60 and force==3


def test_velocity_admission_stamps_server_clock(monkeypatch):
    import queue
    from agx_arm_bridge import arm_commands
    from agx_studio_common.web_security import COMMANDS
    assert 'gripper_velocity' in COMMANDS
    monkeypatch.setattr(arm_commands,'require_boot_home',lambda:None)
    monkeypatch.setattr(arm_commands.time,'monotonic',lambda:10.)
    n=NS(effector_type='agx_gripper',saved_pose_active=False,xyz_active=False,
         busy=False,hold_active=False,workflow_owner=None,recovery_active=False,
         stop_verifying=False,inbox=queue.Queue(),assert_limits_ready=Mock())
    data=dict(cmd='gripper_velocity',client='a',seq=1,velocity_mm_s=20,_gripper_received_at=9999)
    arm_commands.submit_command(n,data)
    assert n.inbox.get_nowait()['_gripper_received_at']==10.


def test_release_never_restores_stale_grasp_after_external_move():
    s=grasp()
    assert s.command('a',11,0,60,100,5,10.5)==(60,1)
    assert not s.contact
