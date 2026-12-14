"""Compatibility tombstone: whole-arm preparation is not gripper rotation."""
from agx_arm_bridge.wrist_rotation import RETIRED_MESSAGE
PREPARED_ROTATIONS = {}
class PreparedRotation:
    def __init__(self, *args, **kwargs):
        raise ValueError(RETIRED_MESSAGE)
