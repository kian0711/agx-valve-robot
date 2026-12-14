"""Offline tests for the jaw-centered base X shortcut."""
import math
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest
from scipy.spatial.transform import Rotation as R

from agx_arm_bridge import jaw_pivot as jaw
from agx_arm_bridge.arm_bridge import Bridge
from agx_arm_bridge.relative_shortcuts import ResidentShortcut, shortcut_target
from agx_arm_bridge.xyz_path_geometry import tcp_fk

MODEL = """<robot name="pivot">
<joint name="drift" type="prismatic"><parent link="base_link"/><child link="slide"/>
<origin xyz="0.2 -0.1 0.4"/><axis xyz="0 1 0"/></joint>
<joint name="turn" type="revolute"><parent link="slide"/><child link="pad"/>
<axis xyz="1 0 0"/></joint>
<joint name="mount" type="fixed"><parent link="pad"/><child link="tcp_link"/>
<origin xyz="-.170 0 .0235"/></joint></robot>"""


def path(angles):
    return NS(joint_names=['drift', 'turn'],
              points=[NS(positions=[0., math.radians(a)]) for a in angles])


def goal():
    return jaw.target([.03, -.1, .4235], [0, 0, 0, 1])[0]


@pytest.mark.parametrize('rpy', [(0, 0, 0), (.7, -.8, 1.6), (-.5, 1.57, -.3)])
def test_pad_midpoint_stays_fixed_in_base_frame(rpy):
    r = R.from_euler('xyz', rpy)
    p = [.1, -.3, .5]
    end, duration, poses = shortcut_target(p, r.as_quat(), jaw.ACTION)
    assert duration == 22.5 and len(poses) == 45 and poses[-1] == end
    for i, pose in enumerate(poses, 1):
        wanted = R.from_euler('x', -2*i, degrees=True) * r
        assert (wanted.inv() * R.from_quat(pose['q'])).magnitude() < 1e-10
        assert jaw.center(pose['p'], pose['q']) == pytest.approx(p + r.apply([.17, 0, -.0235]))


def test_interpolation_matches_scalar_fk():
    trajectory = path([0, -23, -90])
    rot, pos = jaw._sample_fk(trajectory, MODEL)
    for i, a in [(0, 0), (-1, -90)]:
        m = tcp_fk({'turn': math.radians(a), 'drift': 0.}, MODEL)
        assert rot[i] == pytest.approx(m[:3, :3])
        assert pos[i] == pytest.approx(m[:3, 3])
    assert jaw.validate_path(trajectory, goal(), MODEL)['max_jaw_drift_mm'] == 0


@pytest.mark.parametrize('angles', [[0, 90], [0, -30], [0, -40, -38, -90], [0, -91, -90]])
def test_incomplete_or_wrong_rotation(angles):
    with pytest.raises(ValueError):
        jaw.validate_path(path(angles), goal(), MODEL)


def test_intermediate_drift_and_wrong_goal():
    trajectory = path([0, -45, -90])
    trajectory.points[1].positions[0] = .003
    with pytest.raises(ValueError):
        jaw.validate_path(trajectory, goal(), MODEL)
    wrong = goal()
    wrong['p'][2] -= .06
    with pytest.raises(ValueError):
        jaw.validate_path(path([0, -90]), wrong, MODEL)


def test_partial_fraction_rejected():
    rig = NS(operation_generation=1, busy='planning', xyz_active=True,
             xyz_operation={'shortcut': jaw.ACTION}, hold_active=False, emit=Mock())
    Bridge._plan_result(rig, NS(result=lambda: NS(fraction=.9999)), 1, {}, 1)
    assert rig.plan is None and '完整路径不可达' in rig.last_plan_error


def test_arrival_checks_pad_even_when_tcp_and_rotation_are_within_tolerance():
    proc = ResidentShortcut(Mock(), jaw.ACTION, {})
    proc.target = goal()
    feedback = dict(fresh=True, **goal())
    snapshot = dict(telemetry=feedback, execution_ready=True,
                    xyz_operation=dict(seq=proc.seq, phase='done'))
    assert proc.verified(snapshot)
    feedback['p'][1] += .0015
    feedback['q'] = (R.from_euler('z', .4, degrees=True) * R.from_quat(feedback['q'])).as_quat()
    assert not proc.verified(snapshot)


def test_limit_trigger_zone_rejected_even_when_endpoints_clear():
    limits = dict(drift=(-1., 1.), turn=(-2., 2.))
    tr = path([0, -45, -90])
    jaw.check_joint_clearance(tr, limits)
    tr.points[1].positions[0] = .999
    with pytest.raises(ValueError, match='drift'):
        jaw.check_joint_clearance(tr, limits)
