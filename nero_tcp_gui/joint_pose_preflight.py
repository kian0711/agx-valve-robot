"""Read-only ROS joint-goal preflight, sent over SSH; never executes a plan."""
import json
import math
import time

TARGET = [-0.04173082241518442, -1.5851952931238498, 0.012269664641520139,
          2.19159248843676, -0.0495848040491589, 0.02527236756887789,
          1.3791766282184392]
NAMES = [f"joint{i}" for i in range(1, 8)]


def remote():
    import rclpy
    from sensor_msgs.msg import JointState
    from moveit_msgs.msg import Constraints, JointConstraint
    from moveit_msgs.srv import GetMotionPlan
    from rcl_interfaces.srv import GetParameters
    import xml.etree.ElementTree as ET
    rclpy.init()
    node = rclpy.create_node("nero_saved_pose_plan_only")
    latest = {}
    def feedback(msg):
        latest.update(msg=msg, at=time.monotonic())
    node.create_subscription(JointState, "/feedback/joint_states", feedback, 10)
    client = node.create_client(GetMotionPlan, "/plan_kinematic_path")
    try:
        deadline = time.monotonic()+8
        while not latest and time.monotonic()<deadline:
            rclpy.spin_once(node, timeout_sec=.1)
        if not latest or not client.wait_for_service(timeout_sec=5):
            raise RuntimeError("Feedback or planning service unavailable")
        current = dict(zip(latest["msg"].name, latest["msg"].position))
        if any(name not in current for name in NAMES):
            raise RuntimeError("Incomplete joint feedback")
        parameters=node.create_client(GetParameters,"/move_group/get_parameters")
        if not parameters.wait_for_service(timeout_sec=5):
            raise RuntimeError("Cannot verify loaded robot limits")
        model_future=parameters.call_async(GetParameters.Request(names=["robot_description"]))
        rclpy.spin_until_future_complete(node,model_future,timeout_sec=5)
        if not model_future.done():
            raise RuntimeError("Robot description query timeout")
        model=ET.fromstring(model_future.result().values[0].string_value)
        for name,value in zip(NAMES,TARGET):
            limit=model.find(f"joint[@name='{name}']/limit")
            if limit is None:
                raise RuntimeError("Missing joint limit: "+name)
            lo,hi=float(limit.get("lower")),float(limit.get("upper"))
            if not lo<=value<=hi:
                print(json.dumps({"type":"preflight","execute_sent":False,
                    "blocked_joint":name,"target_deg":math.degrees(value),
                    "limits_deg":[math.degrees(lo),math.degrees(hi)],
                    "error":"Saved target exceeds loaded MoveIt joint limits"}),flush=True)
                return
        request = GetMotionPlan.Request()
        req = request.motion_plan_request
        req.group_name = "arm"
        req.start_state.joint_state = latest["msg"]
        req.start_state.is_diff = False
        req.allowed_planning_time = 8.
        req.num_planning_attempts = 3
        req.max_velocity_scaling_factor = .05
        req.max_acceleration_scaling_factor = .05
        constraints = Constraints()
        constraints.joint_constraints = [JointConstraint(joint_name=n, position=q,
            tolerance_above=.0001, tolerance_below=.0001, weight=1.) for n,q in zip(NAMES,TARGET)]
        req.goal_constraints = [constraints]
        future = client.call_async(request)
        rclpy.spin_until_future_complete(node, future, timeout_sec=15)
        if not future.done():
            raise RuntimeError("Joint planning timeout")
        result = future.result().motion_plan_response
        tr = result.trajectory.joint_trajectory
        report = {"type":"preflight", "execute_sent":False,
            "error_code":result.error_code.val,
            "current_deg":[round(math.degrees(current[n]),3) for n in NAMES],
            "delta_deg":[round(math.degrees(q-current[n]),3) for n,q in zip(NAMES,TARGET)],
            "points":len(tr.points)}
        if result.error_code.val==1 and tr.points:
            if set(tr.joint_names)!=set(NAMES):
                raise RuntimeError("Incomplete planned trajectory")
            first=dict(zip(tr.joint_names,tr.points[0].positions))
            last=dict(zip(tr.joint_names,tr.points[-1].positions))
            report["planned_goal_deg"]=[round(math.degrees(last[n]),3) for n in NAMES]
            report["goal_diff_deg"]=[round(math.degrees(last[n]-q),3) for n,q in zip(NAMES,TARGET)]
            report["start_error_deg"]=max(abs(math.degrees(first[n]-current[n])) for n in NAMES)
            report["goal_error_deg"]=max(abs(math.degrees(last[n]-q)) for n,q in zip(NAMES,TARGET))
            stamp=tr.points[-1].time_from_start
            report["duration_s"]=stamp.sec+stamp.nanosec/1e9
            report["goal_verified"]=report["goal_error_deg"]<=.1
        print(json.dumps(report),flush=True)
    except Exception as exc:
        print(json.dumps({"type":"preflight","execute_sent":False,"error":str(exc)}),flush=True)
    finally:
        node.destroy_node()
        rclpy.shutdown()


def local():
    import queue
    from pathlib import Path
    from app import SSHBridge
    events=queue.Queue()
    bridge=SSHBridge(events,source_path=Path(__file__))
    bridge.start("192.168.10.45","dog","/home/dog/agx_arm_ws")
    try:
        deadline=time.monotonic()+40
        while time.monotonic()<deadline:
            try:
                message=events.get(timeout=5)
            except queue.Empty:
                continue
            if message.get("type")=="preflight":
                print(json.dumps(message),flush=True)
                return
            if message.get("type")=="disconnected":
                raise RuntimeError("SSH probe ended without a result")
        raise TimeoutError("No planning report received")
    finally:
        bridge.close()


if __name__=="__main__":
    import sys
    local() if sys.platform=="win32" else remote()
