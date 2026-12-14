"""Check the G11 base-X action without a motion client."""
import math
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest
from scipy.spatial.transform import Rotation as R

from agx_arm_bridge.arm_bridge import Bridge
from agx_arm_bridge.relative_shortcuts import (
    FIXED_WRIST_X, SLOW_X_ACTIONS, check_wrist_path, shortcut_target, validate_x_path)
from agx_arm_bridge.wrist_rotation import RETIRED_ROTATIONS


def test_world_rotation_keeps_wrist_and_moves_fingers():
    assert FIXED_WRIST_X not in RETIRED_ROTATIONS and FIXED_WRIST_X in SLOW_X_ACTIONS
    p = [.03996, -.02542, .47696]
    r = R.from_euler("xyz", [-91.059, -47.588, -176.701], degrees=True)
    target, duration, poses = shortcut_target(p, r.as_quat(), FIXED_WRIST_X)
    assert target == poses[-1] and len(poses) == 45 and duration == 22.5
    for i, pose in enumerate(poses, 1):
        assert pose["p"] == p
        rel = R.from_quat(pose["q"]) * r.inv()
        assert rel.as_rotvec(degrees=True) == pytest.approx([-2*i, 0, 0])
    offset = [.17, 0, -.0235]
    assert np.linalg.norm(r.apply(offset)-R.from_quat(target["q"]).apply(offset)) == pytest.approx(.1795, abs=.0001)


@pytest.mark.parametrize("value,reason", [(0., "完整路径不可达"), (-math.pi/2, "joint7 限位")])
def test_partial_plan_rejected_with_diagnostics(value, reason):
    tr = NS(joint_names=["joint7"], points=[NS(positions=[value])])
    rig = NS(operation_generation=4, busy="planning", xyz_active=True,
             xyz_operation={"shortcut": FIXED_WRIST_X}, hold_active=False, emit=Mock())
    result = NS(fraction=.302, solution=NS(joint_trajectory=tr))
    Bridge._plan_result(rig, NS(result=lambda: result), 1, {}, 4)
    assert rig.plan is None and reason in rig.last_plan_error


def test_mid_path_limit_and_wrist_motion_rejected():
    tr = NS(joint_names=["turn", "slide"], points=[
        NS(positions=[math.radians(x), 0.]) for x in [0, -45, -90]])
    model = """<robot name="test">
    <joint name="turn" type="revolute"><parent link="base_link"/><child link="tool"/>
    <axis xyz="1 0 0"/></joint>
    <joint name="slide" type="prismatic"><parent link="tool"/><child link="tcp_link"/>
    <axis xyz="0 1 0"/></joint></robot>"""
    goal = shortcut_target([0., 0., 0.], [0., 0., 0., 1.], FIXED_WRIST_X)[0]
    assert validate_x_path(tr, goal, model, -1)["max_tcp_drift_mm"] == 0.
    tr.points[1].positions[1] = .003
    with pytest.raises(ValueError, match="偏移"):
        validate_x_path(tr, goal, model, -1)
    with pytest.raises(ValueError, match="slide"):
        check_wrist_path(tr, dict(turn=(-2., 2.), slide=(-.006, .006)), 1.)
