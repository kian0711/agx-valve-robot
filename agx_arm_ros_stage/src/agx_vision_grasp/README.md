# agx_vision_grasp

Camera-to-MoveIt grasp integration for the AGX arm workspace.

## Pipeline

`/camera/depth/color/points` -> elevated-object candidate -> TF to `base_link` ->
`~/target_pose` and RViz marker -> MoveIt `move_action` -> optional gripper action.

The detector in this first version is geometry-only. It finds an elevated point
cluster inside the configured ROI; it is a deterministic integration baseline,
not object-class recognition. A YOLO/ONNX or RGB-D detector can publish the
same target pose later without changing the MoveIt execution side.

## Start in simulation / plan-only mode

```bash
cd ~/agx_arm_ws
source install/setup.bash
ros2 launch agx_arm_moveit demo.launch.py arm_type:=piper effector_type:=agx_gripper
ros2 launch agx_vision_grasp grasp_pipeline.launch.py
ros2 service call /vision_grasp_pipeline/execute std_srvs/srv/SetBool "{data: true}"
```

The default is plan-only. Inspect `~/target_pose`, `~/target_marker`, and the
MoveIt result before enabling motion.

## Explicit real-motion enable

Only after camera-to-robot TF, TCP orientation, collision scene, gripper limits,
and an emergency stop have been checked:

```bash
ros2 launch agx_vision_grasp grasp_pipeline.launch.py allow_motion:=true
```

`allow_gripper_motion` remains false unless explicitly set in the parameter
file. The pipeline does not claim physical grasp success; add a gripper force
or object-retention check before unattended use.
