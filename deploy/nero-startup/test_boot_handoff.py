"""Replay the SDK stage without connecting to hardware or modifying site state."""
import json
import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
import boot_alignment as boot
import boot_health
import startup
from test_boot_isolation import MODEL, STOW, READY, rad


def test_field_alignment_keeps_other_four_axes():
    q = list(map(rad, [.287, -101.646, 1.108, 125.946, -.873, .011, 97.266]))
    sdk = {n: tuple(map(rad, r)) for n, r in zip(MODEL, [
        (-155, 155), (-100, 100), (-158, 158), (-58, 123),
        (-158, 158), (-42, 55), (-90, 90)])}
    target, mode = startup.cold_alignment(q, STOW, READY, MODEL, sdk)
    assert 'inward-only' in mode
    assert [i for i, (x, y) in enumerate(zip(q, target), 1) if x != y] == [2, 4, 7]
    assert all(lo < x < hi for x, (lo, hi) in zip(target, MODEL.values()))
    folded = list(map(rad, [-1.613, -101.761, -8.439, 125.945, 159.456, .736, -89.72]))
    with pytest.raises(startup.AlignmentEnvelopeExceeded):
        startup.cold_alignment(folded, STOW, READY, MODEL, sdk)


def enabled_arm(monkeypatch):
    flags = NS(**dict.fromkeys(boot_health.DRIVER_FAULTS, False), driver_enable_status=True)
    arm = Mock()
    arm.get_arm_status.return_value = NS(msg=NS(arm_status=0, ctrl_mode=1), hz=200)
    arm.get_joint_angles.return_value = NS(msg=list(READY), hz=200)
    arm.get_joint_enable_status.return_value = True
    arm.get_driver_states.return_value = NS(msg=NS(foc_status=flags), hz=50)
    groups = {name: NS() for name in ('joint_12', 'joint_34', 'joint_56', 'joint_7')}
    arm._parser = NS(**groups)
    now = [100.]
    def advance(dt):
        now[0] += dt
        for msg in [arm.get_arm_status(), arm.get_driver_states(1), *groups.values()]:
            msg.timestamp = now[0]
    advance(0)
    monkeypatch.setattr(boot, 'time', NS(time=lambda: now[0], sleep=advance))
    return arm


@pytest.mark.parametrize('problem', ['none', 'driver', 'missing', 'drift', 'disabled', 'mode'])
def test_verify_enabled_position(monkeypatch, problem):
    arm = enabled_arm(monkeypatch)
    if problem == 'driver':
        arm.get_driver_states(2).msg.foc_status.driver_error_status = True
    if problem == 'missing':
        arm._parser.joint_7 = NS(timestamp=99.)
    if problem == 'drift':
        arm.get_joint_angles().msg[4] += rad(.2)
    if problem == 'disabled':
        arm.get_driver_states(3).msg.foc_status.driver_enable_status = False
    if problem == 'mode':
        arm.get_arm_status().msg.ctrl_mode = 0
    guard = Mock()
    if problem == 'none':
        assert boot.verify_alignment(arm, READY, MODEL, guard) == READY
        assert guard.call_count == 2
    else:
        with pytest.raises(RuntimeError):
            boot.verify_alignment(arm, READY, MODEL, guard)


@pytest.mark.parametrize('offset', [0, 5])
def test_enabled_restart_never_repositions_arm(monkeypatch, offset):
    arm = enabled_arm(monkeypatch)
    arm.get_joint_angles().msg[0] += rad(offset)
    sdk = NS(AgxArmFactory=NS(create_arm=lambda cfg: arm),
             create_agx_arm_config=lambda **kw: {'joint_limits': MODEL},
             resolve_firmware_profile=lambda *args: 'v120')
    monkeypatch.setitem(sys.modules, 'pyAgxArm', sdk)
    monkeypatch.setattr(startup, 'load_target', lambda: ({'firmware': 'v120'}, STOW))
    guard = Mock()
    def run():
        return startup.run_arm(seed_limits=MODEL, prepare_planning=True, guard=guard,
                               commissioned=READY, recover_boot_fault=True,
                               verify_alignment=lambda a, q: boot.verify_alignment(a, q, MODEL, guard))
    if offset:
        with pytest.raises(RuntimeError):
            run()
    else:
        assert run() == READY
    arm.enable.assert_not_called()
    arm.move_j.assert_not_called()
    arm.set_follower_mode.assert_not_called()
    arm.disconnect.assert_called_once()


@pytest.mark.parametrize('failed', [False, True])
def test_sdk_handoff_once_per_boot(tmp_path, monkeypatch, failed):
    config = tmp_path / 'config'
    config.write_text('{"enabled":true}')
    bid = tmp_path / 'boot'
    bid.write_text('test')
    monkeypatch.setattr(boot, 'CONFIG', config)
    monkeypatch.setattr(boot, 'BOOT_ID', bid)
    fn = Mock(return_value=(READY, True))
    monkeypatch.setattr(boot, 'align', fn)
    if failed:
        fn.side_effect = startup.AlignmentEnvelopeExceeded()
        with pytest.raises(startup.AlignmentEnvelopeExceeded):
            boot.main()
    else:
        boot.main()
    state = json.loads((tmp_path / 'boot-home-state.json').read_text())
    assert state['boot_id'] == 'test'
    if failed:
        assert state['phase'] == 'failed' and state['alignment_failed']
    else:
        assert state['phase'] == 'waiting' and state['aligned_rad'] == READY
        assert state['verify_ready_only']
    with pytest.raises(RuntimeError, match='already attempted'):
        boot.main()
    fn.assert_called_once()


def test_approved_cold_start_uses_single_inward_command_then_verifies(monkeypatch):
    arm = enabled_arm(monkeypatch)
    arm.get_arm_status().msg.arm_status = 6
    q = list(map(rad, [.287, -101.646, 1.108, 125.946, -.873, .011, 97.266]))
    arm.get_joint_angles.return_value.msg = q.copy()
    def enable(*args, **kwargs):
        arm.get_arm_status().msg.arm_status = 0
        return True
    arm.enable.side_effect = enable
    arm.move_j.side_effect = lambda v: setattr(arm.get_joint_angles(), 'msg', v.copy())
    sdk = NS(AgxArmFactory=NS(create_arm=lambda cfg: arm),
             create_agx_arm_config=lambda **kw: {'joint_limits': MODEL},
             resolve_firmware_profile=lambda *args: 'v120')
    monkeypatch.setitem(sys.modules, 'pyAgxArm', sdk)
    monkeypatch.setattr(startup, 'load_target', lambda: ({'firmware': 'v120'}, STOW))
    monkeypatch.setattr(boot_health, 'wait_boot_feedback', lambda *args: q.copy(), raising=False)
    guard = Mock()
    aligned = startup.run_arm(seed_limits=MODEL, prepare_planning=True, guard=guard,
                              commissioned=READY, recover_boot_fault=True,
                              verify_alignment=lambda a, v: boot.verify_alignment(a, v, MODEL, guard))
    arm.set_speed_percent.assert_called_once_with(5)
    arm.move_j.assert_called_once_with(aligned)
    assert [i for i, (x, y) in enumerate(zip(q, aligned), 1) if x != y] == [2, 4, 7]
    arm.disconnect.assert_called_once()
