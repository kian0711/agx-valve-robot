"""Old whole-arm preparation commands must never start motion."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from agx_task_workflow.prepared_rotation import PreparedRotation
from agx_task_workflow.dog_ops_bridge import DogOpsBridge
from agx_arm_bridge.wrist_rotation import RETIRED_ROTATIONS

@pytest.mark.parametrize('action', sorted(RETIRED_ROTATIONS))
def test_retired_recovery_rejects_before_touching_robot(action):
    bridge=object.__new__(DogOpsBridge)
    with pytest.raises(ValueError,match='旧整臂旋转操作已停用'):
        bridge.recover_arm(pose_id=action,return_only=True,client='operator',seq=1)

@pytest.mark.parametrize('action', sorted(RETIRED_ROTATIONS))
def test_old_adapter_never_submits(action):
    arm=NS(submit=Mock())
    with pytest.raises(ValueError,match='已停用'):PreparedRotation(arm,action,{},Mock())
    arm.submit.assert_not_called()
