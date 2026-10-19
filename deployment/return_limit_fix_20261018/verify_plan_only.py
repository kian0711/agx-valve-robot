"""Query MoveIt and validate an inward recovery; no execution API exists here."""
import importlib
import json
from pathlib import Path
import sys
from types import ModuleType
import urllib.request

import rclpy
from moveit_msgs.msg import Constraints, JointConstraint
from moveit_msgs.srv import GetMotionPlan
from sensor_msgs.msg import JointState

candidate=ModuleType('return_candidate')
candidate.__path__=[str(Path(__file__).resolve().parent),'/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector']
sys.modules['return_candidate']=candidate
from return_candidate.arm_bridge import JOINT_LIMITS
from return_candidate.limit_recovery import retreat_target
from return_candidate.saved_pose import validate_path
from return_candidate.motion_speed import model_speed_limits

state=json.load(urllib.request.urlopen('http://localhost:8082/api/arm/status'))
assert state['telemetry']['fresh'] and not state['telemetry']['busy']
actual={n:state['telemetry']['joints'][n] for n in JOINT_LIMITS}
target=retreat_target(actual,JOINT_LIMITS)
assert target is not None
rclpy.init();node=rclpy.create_node('return_recovery_plan_only_check')
try:
    client=node.create_client(GetMotionPlan,'/plan_kinematic_path')
    assert client.wait_for_service(timeout_sec=5),'planning service unavailable'
    request=GetMotionPlan.Request();req=request.motion_plan_request
    req.group_name='arm';req.start_state.is_diff=True
    req.start_state.joint_state=JointState(name=list(JOINT_LIMITS),position=list(actual.values()))
    req.allowed_planning_time=5.;req.num_planning_attempts=3
    req.max_velocity_scaling_factor=1.;req.max_acceleration_scaling_factor=1.
    c=Constraints();c.joint_constraints=[JointConstraint(joint_name=n,position=q,tolerance_above=.0001,tolerance_below=.0001,weight=1.) for n,q in target.items()]
    req.goal_constraints=[c]
    future=client.call_async(request);rclpy.spin_until_future_complete(node,future,timeout_sec=12)
    assert future.done() and future.result() is not None,'planning timeout'
    response=future.result().motion_plan_response
    assert response.error_code.val==1,f'planning failed: {response.error_code.val}'
    tr=response.trajectory.joint_trajectory
    _,seconds,scale=validate_path(tr,target,actual,JOINT_LIMITS,1.,model_speed_limits(),recovery_start=True)
    print(json.dumps({'planned_only':True,'points':len(tr.points),'duration_s':round(seconds*scale,3),'target_joint4_rad':target['joint4'],'validated':True}))
finally:
    node.destroy_node();rclpy.shutdown()
