"""Retired arm-rotation shortcuts: these do not control the gripper motor."""
RETIRED_ROTATIONS = frozenset(('relative_base_x90','relative_base_x_minus90',
    'prepare_base_x90','prepare_base_x_minus90','gripper_wrist_plus90','gripper_wrist_minus90'))
RETIRED_MESSAGE = '该按钮控制的是机械臂关节，现已停用；夹爪电机请使用独立开合控制'
