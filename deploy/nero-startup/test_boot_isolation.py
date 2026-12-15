"""No bus, motors, ROS or web calls in these tests."""
from math import radians as rad
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import pytest
import startup
import gripper_boot_check as boot

MODEL = dict(zip(('joint'+str(i) for i in range(1, 8)), (
    (-2.70526, 2.70526), (-1.74, 1.74), (-2.75, 2.75),
    (-1.01, 2.14), (-2.75, 2.75), (-.73, .95), (-1.5707963, 1.5707963))))
STOW = list(map(rad, [1.719, -94.636, .683, 122.442, .001, 1.413, 69.939]))
READY = list(map(rad, [1.705, -94.465, .631, 120.321, .008, 1.409, .001]))


def test_near_ready_aligns_only_outside_joints_and_never_rotates_wrist():
    measured = READY.copy()
    measured[1], measured[3] = rad(-101.76), rad(125.94)
    with pytest.raises(startup.AlignmentEnvelopeExceeded):
        startup.cold_alignment(measured, STOW, None, MODEL, MODEL)
    target, reason = startup.cold_alignment(measured, STOW, READY, MODEL, MODEL)
    assert 'verified operator' in reason
    assert target[1] > measured[1] and target[3] < measured[3]
    assert all(target[i] == measured[i] for i in (0, 2, 4, 5, 6))


def test_existing_stow_alignment_unchanged():
    measured = list(map(rad, [-2.08, -101.763, .362, 125.95, .925, -1.566, 97.282]))
    assert startup.cold_alignment(measured, STOW, READY, MODEL, MODEL) == (
        startup.preparation_target(measured, STOW, MODEL, MODEL))


@pytest.mark.parametrize('angles', [
    [.425, -101.762, -8.114, 125.94, 159.424, .737, -89.343],
    [.48, -101.763, 8.607, 125.903, 159.433, -13.795, -87.951],
    [1.7, -101.76, .63, 125.94, 12., 1.41, 0.],
])
def test_unsupported_start_must_not_auto_enable(angles):
    with pytest.raises(startup.AlignmentEnvelopeExceeded):
        startup.cold_alignment(list(map(rad, angles)), STOW, READY, MODEL, MODEL)


def test_gripper_boot_does_not_use_arm_or_web_control(monkeypatch):
    import sys
    arm, grip = Mock(), Mock()
    arm.init_effector.return_value = grip
    msg = NS(timestamp=99.9, hz=50)
    grip.get_gripper_status.return_value = msg
    grip.get_gripper_teaching_pendant_param.return_value = NS(msg=NS(max_range_config=.1))
    sdk = NS(AgxArmFactory=NS(create_arm=lambda config: arm),
             create_agx_arm_config=lambda **kw: {}, resolve_firmware_profile=lambda *a: 'v120')
    monkeypatch.setitem(sys.modules, 'pyAgxArm', sdk)
    monkeypatch.setitem(sys.modules, 'gripper_control', NS(gripper_sample=Mock()))
    monkeypatch.setattr(sys, 'argv', ['check'])
    with patch.object(boot, 'can_ready', return_value=True), patch.object(boot, 'save') as save, \
         patch.object(boot.time, 'sleep'), patch.object(boot.time, 'time', return_value=100.), \
         patch.object(boot, 'verify_drive', return_value=('ready','ok',dict(width_mm=1.,enabled=True))):
        boot.main()
    assert [c[0] for c in arm.method_calls] == ['init_effector', 'connect', 'disconnect']
    assert [c[0] for c in grip.method_calls] == ['get_gripper_status', 'get_gripper_teaching_pendant_param']
    assert save.call_args.kwargs['motion_sent'] is False
