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
        assert target < w and w-target <= 5 and f==1.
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

def test_opening_obstruction_does_not_report_missing_grasp():
    s=start(v=20)
    with pytest.raises(ValueError,match='张开受阻.*30.00 mm.*35.00 mm') as exc:
        for n in range(1,30):
            t=10+n*.05
            s.command('a',n+1,20,30,100,5,t)
            s.tick(30,0,t)
    assert '夹持力' not in str(exc.value) and not s.contact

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
    status=NS(width=.03,force=0.,driver_enable_status=True)
    return NS(gripper_at=10.,_healthy=Mock(),assert_limits_ready=Mock(),_gripper_ready=Mock(return_value=status),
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
    assert 55<=target<=60 and force==1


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


def test_disabled_gripper_enables_at_current_width_before_travel(monkeypatch):
    clock=[10.];monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic',lambda:clock[0])
    n=node();status=n._gripper_ready.return_value;status.driver_enable_status=False
    handle(n,request());n._send_gripper_can.assert_called_once_with(30.,1.)
    assert n.gripper_stream.active and n.gripper_stream.enable_deadline==10.8
    tick(n,10.1);assert n._send_gripper_can.call_count==1
    clock[0]=10.2;handle(n,dict(request(10.2),seq=2))
    assert n._send_gripper_can.call_count==1 # no duplicate enable and no travel
    status.driver_enable_status=True;tick(n,10.25)
    assert n._send_gripper_can.call_count==1
    tick(n,10.3)
    assert n._send_gripper_can.call_args.args==(pytest.approx(29),1.)
    assert n.gripper_stream.enable_deadline==0.

def test_enable_without_feedback_times_out_despite_live_operator(monkeypatch):
    clock=[10.];monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic',lambda:clock[0])
    n=node();n._gripper_ready.return_value.driver_enable_status=False
    handle(n,request())
    for seq in range(2,6):
        clock[0]=10+(seq-1)*.2;handle(n,dict(request(clock[0]),seq=seq));tick(n,clock[0])
    n._hold_gripper.assert_called_once()
    assert '使能确认' in n.gripper_stream.failure
    n._send_gripper_can.assert_called_once_with(30.,1.)

def test_neutral_cancels_enable_wait(monkeypatch):
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic',lambda:10.)
    n=node();n._gripper_ready.return_value.driver_enable_status=False
    handle(n,request());handle(n,dict(request(),seq=2,velocity_mm_s=0))
    n._hold_gripper.assert_called_once()
    assert n.gripper_stream.enable_deadline==0 and not n.gripper_stream.active
    assert n._send_gripper_can.call_count==1

def test_failed_session_preserves_original_reason():
    s=start();s.failure='驱动停止：原始故障';s.blocked_owners.add('a');s.active=False
    with pytest.raises(ValueError,match='原始故障'):s.command('a',2,-20,30,100,5,10.1)
    s.command('b',1,-20,30,100,5,10.2)
    assert not s.failure

def test_neutral_does_not_enable_disabled_gripper(monkeypatch):
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic',lambda:10.)
    n=node();n._gripper_ready.return_value.driver_enable_status=False
    handle(n,dict(request(),velocity_mm_s=0));n._send_gripper_can.assert_not_called()


@pytest.mark.parametrize('fault',['homing_status','voltage_too_low','motor_overheating','driver_overcurrent','driver_overheating','sensor_status','driver_error_status'])
def test_enable_wait_does_not_bypass_firmware_faults(monkeypatch,fault):
    from agx_arm_bridge.arm_bridge import Bridge
    monkeypatch.setattr('agx_arm_bridge.arm_bridge.time.monotonic',lambda:10.)
    fields=dict(driver_enable_status=False,homing_status=False,voltage_too_low=False,motor_overheating=False,
                driver_overcurrent=False,driver_overheating=False,sensor_status=False,driver_error_status=False)
    n=NS(effector_type='agx_gripper',gripper_at=10.,status_at=10.,status=NS(err_status=0),gripper_status=NS(**fields))
    assert Bridge._gripper_ready(n,allow_disabled=True) is n.gripper_status
    with pytest.raises(ValueError,match='使能'):Bridge._gripper_ready(n)
    setattr(n.gripper_status,fault,True)
    with pytest.raises(ValueError):Bridge._gripper_ready(n,allow_disabled=True)


def test_zero_feedback_after_enable_reports_power_check_without_retry(monkeypatch):
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic', lambda: 10.)
    n = node()
    n._gripper_ready.return_value = NS(width=0., force=0., driver_enable_status=False)
    handle(n, dict(request(), velocity_mm_s=5))
    n.gripper_stream.deadline = 11.
    tick(n, 10.81)
    assert '供电' in n.gripper_stream.failure
    n._send_gripper_can.assert_called_once_with(0., 1.)
    n._hold_gripper.assert_called_once()


def test_sustained_load_only_boosts_away_from_closed_stop():
    for width, sustained in [(30., True), (30., False), (.9, True)]:
        s = start(width=width)
        for i in range(1, 11):
            now = 10 + i * .05
            s.command('a', i+1, -20, width, 100, 5, now)
            _, force = s.tick(width, .9 if sustained or i == 8 else 0., now)
            if i < 6 or not sustained or width < 1:
                assert force == 1.
        assert s.contact == (sustained and width >= 1.)
        if s.contact:
            assert force == MAX_FORCE
            assert s.command('a', 12, 0, width, 100, 5, 10.6)[1] == MAX_FORCE


def held_node(monkeypatch, width=30.):
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic', lambda: 11.)
    n = node()
    n.gripper_stream = s = grasp()
    n.gripper_at = 11.
    s.command('a', 11, 0, 30, 100, 5, 10.5)
    s.owner = 'g11-gripper-test'
    n.gripper_status = n._gripper_ready.return_value
    n.gripper_status.width = width / 1000.
    for at in (10.7, 10.8, 10.9, 11.):
        n.gripper_at = at
        tick(n, at)
    n._send_gripper_can.assert_not_called()
    n.gripper_command = Mock(side_effect=lambda *a, **kw: setattr(n, 'gripper_stream', None))
    return n, dict(request(11), client=s.owner, velocity_mm_s=0, seq=12, release_grasp=True)


def test_relax_once_relative_to_measured_width(monkeypatch):
    n, data = held_node(monkeypatch, 30.2)
    handle(n, data)
    n.gripper_command.assert_called_once_with(dict(target_mm=pytest.approx(35.2), force_n=.5, seq=12),
                                              allow_enable=False)
    with pytest.raises(ValueError):
        handle(n, dict(data, seq=13))
    assert n.gripper_command.call_count == 1
    n._send_gripper_can.assert_not_called()


@pytest.mark.parametrize('reason', ['disabled', 'moving', 'slip', 'wrong_owner', 'busy', 'stale',
                                    'replay', 'no_grasp', 'stroke', 'nonzero', 'failed'])
def test_relax_refuses_unsafe_or_ambiguous_state(monkeypatch, reason):
    n, data = held_node(monkeypatch)
    s = n.gripper_stream
    if reason == 'disabled': n._gripper_ready.return_value.driver_enable_status = False
    if reason == 'moving': s.active = True
    if reason == 'slip': n._gripper_ready.return_value.width = .032
    if reason == 'wrong_owner': data['client'] = 'g11-gripper-other'
    if reason == 'busy': n.gripper_busy = True
    if reason == 'stale': data['_gripper_received_at'] = 10.
    if reason == 'replay': data['seq'] = 11
    if reason == 'no_grasp': s.contact = False
    if reason == 'stroke': n.gripper_max_mm = 34.
    if reason == 'nonzero': data['velocity_mm_s'] = -1
    if reason == 'failed': s.failure = 'timeout'
    with pytest.raises(ValueError):
        handle(n, data)
    n.gripper_command.assert_not_called()
    n._send_gripper_can.assert_not_called()


def test_single_stale_feedback_cannot_trigger_force_boost():
    s = start()
    for i in range(1, 12):
        now = 10 + i * .05
        s.command('a', i + 1, -20, 30., 100, 5, now)
        assert s.tick(30., .95, now, feedback_at=10.1)[1] == 1.
    assert not s.contact


def test_contact_limits_remaining_closing_travel():
    assert grasp().target >= 29.


@pytest.mark.parametrize('width', [36.858, 36.922, 36.485])
def test_loaded_grip_settles_toward_target_then_opens_from_actual_width(monkeypatch, width):
    n, data = held_node(monkeypatch, width)
    n.gripper_stream.anchor, n.gripper_stream.target = 37.396, 36.396
    handle(n, data)
    n.gripper_command.assert_called_once_with(dict(target_mm=pytest.approx(width + 5.), force_n=.5, seq=12),
                                              allow_enable=False)


@pytest.mark.parametrize('reason', ['still_moving', 'stable_slip', 'frozen_stamp', 'feedback_gap', 'disabled'])
def test_release_requires_recent_stable_samples_inside_grasp_envelope(monkeypatch, reason):
    n, data = held_node(monkeypatch, 28. if reason == 'stable_slip' else 30.)
    if reason == 'still_moving':
        n.gripper_status.width = .0296
    if reason == 'frozen_stamp':
        n.gripper_at = 10.5
    if reason == 'feedback_gap':
        n.gripper_stream.settled_at = 10.6
    if reason == 'disabled':
        n.gripper_status.driver_enable_status = False
        tick(n, 11.)
        n.gripper_status.driver_enable_status = True
    with pytest.raises(ValueError, match='保持范围'):
        handle(n, data)
    n.gripper_command.assert_not_called()
    n._send_gripper_can.assert_not_called()


def test_relax_then_fresh_g11_close_after_arrival(monkeypatch):
    """No motion on release alone and no old hold force on a new close."""
    from agx_arm_bridge.arm_bridge import Bridge
    n, data = held_node(monkeypatch)
    n.busy = None
    n._gripper_frame = Mock()
    n.gripper_command = lambda *a, **kw: Bridge.gripper_command(n, *a, **kw)
    handle(n, data)
    n._send_gripper_can.assert_called_once_with(35., .5)
    assert n.gripper_stream is None and n.gripper_busy
    # Supply a settled arrival from the simulated drive, then a new operator input.
    n.gripper_status.width = .035
    n.gripper_busy = False
    n._send_gripper_can.reset_mock()
    tick(n, 11.)
    n._send_gripper_can.assert_not_called()
    clock = [12.]
    monkeypatch.setattr('agx_arm_bridge.gripper_stream.time.monotonic', lambda: clock[0])
    n.gripper_status.force = 0.
    for i in range(50):
        now = 12. + i * .06
        clock[0] = n.gripper_at = now
        handle(n, dict(request(now), client='g11-gripper-next', seq=100+i))
        if not i:
            continue
        tick(n, now)
        target, force = n._send_gripper_can.call_args.args
        assert force == 1. and 0 <= target <= n.gripper_status.width * 1000 + 1e-6
        n.gripper_status.width = target / 1000.
    assert target == 0. and not n.gripper_stream.contact
    handle(n, dict(request(now), client='g11-gripper-next', seq=150, velocity_mm_s=0))
    assert not n.gripper_busy and not n.gripper_stream.active


@pytest.mark.parametrize("answers,expected", [
    ([70.], 70.), ([ValueError(), 100.], 100.), ([OSError(), ValueError()], None),
])
def test_boot_range_recheck_is_bounded_and_read_only(monkeypatch, answers, expected):
    from agx_arm_bridge.arm_bridge import Bridge
    n = node()
    n.gripper_max_mm = n.gripper_seq = None
    n.get_logger = Mock()
    n._configured_gripper_max_mm = Mock(side_effect=answers)
    pause = Mock()
    monkeypatch.setattr('agx_arm_bridge.arm_bridge.time.sleep', pause)
    Bridge._load_gripper_range(n)
    assert n.gripper_max_mm == expected
    assert n._configured_gripper_max_mm.call_count == len(answers)
    assert pause.call_count == len(answers) - 1
    n._send_gripper_can.assert_not_called()


def test_range_reply_cannot_change_an_operator_session():
    from agx_arm_bridge.arm_bridge import Bridge
    n = node()
    n.gripper_max_mm = n.gripper_seq = None
    def raced():
        n.gripper_seq = 1
        return 100.
    n._configured_gripper_max_mm = raced
    Bridge._load_gripper_range(n)
    assert n.gripper_max_mm is None
    n._send_gripper_can.assert_not_called()
