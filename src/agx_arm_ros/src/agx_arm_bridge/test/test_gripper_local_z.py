"""Frame and interlock regression tests without motion clients."""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest
from scipy.spatial.transform import Rotation as R

from agx_arm_bridge import gripper_local_z as spin
from agx_arm_bridge.arm_bridge import Bridge
from agx_arm_bridge.relative_shortcuts import SLOW_X_ACTIONS, shortcut_target


MODEL = """<robot name="test">
<joint name="tcp" type="fixed"><parent link="link7"/><child link="tcp_link"/>
<origin xyz="0 0 0"/></joint>
<joint name="mount" type="fixed"><parent link="link7"/><child link="gripper_flange"/>
<origin xyz=".031 0 -.0235" rpy="-1.5708 0 -1.5708"/></joint>
<joint name="base" type="fixed"><parent link="gripper_flange"/><child link="gripper_base"/>
<origin xyz="0 0 .006"/></joint></robot>"""


@pytest.mark.parametrize("rpy", [(0, 0, 0), (.7, -.8, 1.6), (-.5, 1.57, -.3)])
def test_gripper_not_base_or_tool_z(rpy):
    p = np.array([.19, -.02, .35])
    wrist = R.from_euler("xyz", rpy)
    end, duration, poses = shortcut_target(p.tolist(), wrist.as_quat(), spin.ACTION, model_xml=MODEL)
    assert spin.ACTION in SLOW_X_ACTIONS and duration == 22.5 and len(poses) == 45
    flange = np.array([.031, 0., -.0235])
    base = wrist * R.from_euler("xyz", [-1.5708, 0, -1.5708])
    for i, pose in enumerate(poses, 1):
        r = R.from_quat(pose["q"])
        g = r * R.from_euler("xyz", [-1.5708, 0, -1.5708])
        assert (base.inv()*g).as_rotvec(degrees=True) == pytest.approx([0, 0, -2*i])
        assert g.apply([0, 0, 1]) == pytest.approx(base.apply([0, 0, 1]))
        assert pose["p"] + r.apply(flange) == pytest.approx(p + wrist.apply(flange))
    assert np.linalg.norm(end["p"] - p) == pytest.approx(.0235*np.sqrt(2), abs=1e-6)


@pytest.mark.parametrize("model", [None, MODEL.replace("-.0235", "0"), MODEL.replace("fixed", "revolute")])
def test_wrong_mount_is_not_accepted(model):
    with pytest.raises(ValueError):
        spin.target([0, 0, 0], [0, 0, 0, 1], model)


def test_wrong_direction_wrong_frame_drift_and_partial(monkeypatch):
    p = np.array([.19, -.02, .35])
    r = R.from_euler("xyz", [.3, -.6, .8])
    end, _, poses = spin.target(p, r.as_quat(), MODEL)
    rot = R.from_quat([r.as_quat()] + [v["q"] for v in poses]).as_matrix()
    pos = np.array([p] + [v["p"] for v in poses])
    tr = NS(points=[0, 1])
    monkeypatch.setattr(spin.jaw_pivot, "_sample_fk", lambda *args: (rot, pos))
    assert spin.validate_path(tr, end, MODEL)["max_axis_drift_mm"] < .01
    pos[8, 0] += .003
    with pytest.raises(ValueError):
        spin.validate_path(tr, end, MODEL)
    pos[8, 0] -= .003
    for angles in ([0., 90.], [0., -45.], [0., -35., -25., -90.]):
        offset, mount = spin.mount(MODEL)
        rot = (r * mount * R.from_euler("z", angles, degrees=True) * mount.inv()).as_matrix()
        pos = p + r.apply(offset) - rot @ offset
        with pytest.raises(ValueError):
            spin.validate_path(tr, end, MODEL)
    rot = (R.from_euler("x", [0., -90.], degrees=True) * r).as_matrix()
    pos = np.tile(p, (2, 1))
    with pytest.raises(ValueError):
        spin.validate_path(tr, end, MODEL)


def test_limit_message_and_partial_rejection():
    for value, reason in [(.95, "joint6 限位"), (0., "完整路径不可达")]:
        tr = NS(joint_names=["joint6"], points=[NS(positions=[value])])
        rig = NS(operation_generation=4, busy="planning", xyz_active=True,
                 xyz_operation={"shortcut": spin.ACTION}, hold_active=False, emit=Mock())
        result = NS(fraction=.78, solution=NS(joint_trajectory=tr))
        Bridge._plan_result(rig, NS(result=lambda: result), 1, {}, 4)
        assert rig.plan is None and reason in rig.last_plan_error
        assert rig.last_plan_error.startswith("夹爪自转")
