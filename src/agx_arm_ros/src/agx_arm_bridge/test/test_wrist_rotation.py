"""All mistaken rotation entries reject before accessing any hardware."""
from types import SimpleNamespace as NS
import pytest
from agx_arm_bridge.wrist_rotation import RETIRED_ROTATIONS
from agx_arm_bridge.arm_application import ArmApplication
from agx_arm_bridge.saved_pose import SavedPoseControl
from agx_task_workflow.dog_ops_bridge import DogOpsBridge

@pytest.mark.parametrize('action',sorted(RETIRED_ROTATIONS))
def test_old_xyz_action_cannot_move(action):
    with pytest.raises(ValueError,match='已停用'):
        ArmApplication.start_xyz(NS(),{'shortcut':action},True)

@pytest.mark.parametrize('action',sorted(RETIRED_ROTATIONS))
def test_old_saved_pose_action_cannot_move(action):
    with pytest.raises(ValueError,match='已停用'):
        SavedPoseControl.start_saved_pose(NS(),{'pose_id':action})

@pytest.mark.parametrize('action',sorted(RETIRED_ROTATIONS))
def test_old_recovery_action_cannot_move(action):
    with pytest.raises(ValueError,match='已停用'):
        DogOpsBridge.recover_arm(NS(),pose_id=action,return_only=True,client='cached-ui',seq=1)
