"""Supervised small joint-pose return. Planning by default; --execute opts in."""
import json
import math
import sys
import time


def remote():
    import xml.etree.ElementTree as ET
    import rclpy
    from rclpy.action import ActionClient
    from sensor_msgs.msg import JointState
    from agx_arm_msgs.msg import AgxArmStatus
    from action_msgs.msg import GoalStatusArray
    from rcl_interfaces.srv import GetParameters
    from moveit_msgs.srv import GetMotionPlan
    from moveit_msgs.msg import Constraints, JointConstraint, DisplayTrajectory
    from moveit_msgs.action import ExecuteTrajectory
    from std_srvs.srv import SetBool, Empty
    command=json.loads(sys.stdin.readline())
    names=[f"joint{i}" for i in range(1,8)]
    target=command["target"]
    if set(target)!=set(names) or not all(math.isfinite(v) for v in target.values()):
        raise ValueError("Invalid joint target")
    def emit(kind,**data):
        print(json.dumps(dict(type=kind,**data)),flush=True)
    rclpy.init()
    node=rclpy.create_node("nero_saved_pose_return")
    feedback={}
    active={}
    def receive(key,msg):
        feedback[key]=(msg,time.monotonic())
    for topic,key in [("/feedback/joint_states","real"),("/control/joint_states","control")]:
        node.create_subscription(JointState,topic,lambda msg,k=key:receive(k,msg),10)
    node.create_subscription(AgxArmStatus,"/feedback/arm_status",lambda msg:receive("status",msg),10)
    for group in ["arm","gripper"]:
        node.create_subscription(GoalStatusArray,f"/{group}_controller/follow_joint_trajectory/_action/status",
            lambda msg,k=group:active.update({k:any(s.status in (1,2,3) for s in msg.status_list)}),10)
    plan_client=node.create_client(GetMotionPlan,"/plan_kinematic_path")
    param_client=node.create_client(GetParameters,"/move_group/get_parameters")
    action=ActionClient(node,ExecuteTrajectory,"/execute_trajectory")
    display=node.create_publisher(DisplayTrajectory,"/display_planned_path",1)
    gate=node.create_client(SetBool,"/control_enable")
    stop=node.create_client(Empty,"/emergency_stop")
    handle=None
    executing=False
    def spin_for(seconds):
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            rclpy.spin_once(node,timeout_sec=.05)
    def state(check_idle=False):
        now=time.monotonic()
        if any(k not in feedback or now-feedback[k][1]>.8 for k in ["real","control","status"]):
            raise RuntimeError("Feedback missing or stale")
        msg=feedback["real"][0]
        actual=dict(zip(msg.name,msg.position))
        control=dict(zip(feedback["control"][0].name,feedback["control"][0].position))
        status=feedback["status"][0]
        if status.err_status or status.ctrl_mode!=1 or status.mode_feedback!=1:
            raise RuntimeError("Arm fault or control mode not ready")
        if any(n not in actual or not math.isfinite(actual[n]) for n in names):
            raise RuntimeError("Invalid real joint feedback")
        if check_idle:
            if any(active.values()) or status.motion_status!=0:
                raise RuntimeError("Another controller is moving")
            if any(n not in control or abs(actual[n]-control[n])>.03 for n in names):
                raise RuntimeError("MoveIt control state is not aligned with real joints")
        return actual
    def wait(future,seconds):
        until=time.monotonic()+seconds
        while not future.done() and time.monotonic()<until:
            rclpy.spin_once(node,timeout_sec=.05)
            if executing:state()
        if not future.done():raise TimeoutError("ROS request timed out")
        return future.result()
    try:
        # DDS discovery can take several seconds after startup; wait for all
        # three streams without relaxing their freshness requirement.
        discovery_deadline=time.monotonic()+10
        while time.monotonic()<discovery_deadline:
            rclpy.spin_once(node,timeout_sec=.05)
            if all(k in feedback and time.monotonic()-feedback[k][1]<.8 for k in ["real","control","status"]):
                break
        start=state(True)
        # A larger supervised return requires an explicit reviewed excursion budget.
        reviewed_budget = float(command.get("reviewed_excursion_deg", 10))
        if not math.isfinite(reviewed_budget) or not 0 < reviewed_budget <= 120:
            raise ValueError("Invalid reviewed return excursion budget")
        max_excursion = reviewed_budget if command.get("execute") else 180
        if any(abs(target[n]-start[n])>math.radians(max_excursion) for n in names):
            raise RuntimeError(f"Saved pose exceeds reviewed {max_excursion:g} degree return budget")
        if max(abs(target[n]-start[n]) for n in names)<math.radians(.15):
            emit("result",ok=True,moved=False,max_error_deg=math.degrees(max(abs(target[n]-start[n]) for n in names)))
            return
        if not param_client.wait_for_service(timeout_sec=5) or not plan_client.wait_for_service(timeout_sec=5):
            raise RuntimeError("MoveIt services unavailable")
        model=wait(param_client.call_async(GetParameters.Request(names=["robot_description"])),5)
        tree=ET.fromstring(model.values[0].string_value)
        limits={}
        for name in names:
            spec=tree.find(f"joint[@name='{name}']/limit")
            if spec is None:raise RuntimeError("Missing model limits")
            limits[name]=(float(spec.get("lower")),float(spec.get("upper")))
            if not limits[name][0]<=target[name]<=limits[name][1]:raise RuntimeError("Target outside loaded joint limit: "+name)
        request=GetMotionPlan.Request()
        req=request.motion_plan_request
        req.group_name="arm"
        req.start_state.joint_state=feedback["real"][0]
        req.allowed_planning_time=5.
        req.num_planning_attempts=3
        req.max_velocity_scaling_factor=.03
        req.max_acceleration_scaling_factor=.03
        goal=Constraints()
        goal.joint_constraints=[JointConstraint(joint_name=n,position=target[n],tolerance_above=.0001,tolerance_below=.0001,weight=1.) for n in names]
        req.goal_constraints=[goal]
        result=wait(plan_client.call_async(request),12).motion_plan_response
        trajectory=result.trajectory.joint_trajectory
        if result.error_code.val!=1 or not trajectory.points or set(trajectory.joint_names)!=set(names):
            raise RuntimeError("Joint plan failed: "+str(result.error_code.val))
        first=dict(zip(trajectory.joint_names,trajectory.points[0].positions))
        last=dict(zip(trajectory.joint_names,trajectory.points[-1].positions))
        goal_error=max(abs(last[n]-target[n]) for n in names)
        excursion=0.
        for point in trajectory.points:
            if len(point.positions)!=7:raise RuntimeError("Incomplete trajectory point")
            for n,q in zip(trajectory.joint_names,point.positions):
                if not math.isfinite(q) or not limits[n][0]<=q<=limits[n][1]:raise RuntimeError("Invalid trajectory limit")
                excursion=max(excursion,abs(q-start[n]))
        if goal_error>math.radians(.1) or excursion>math.radians(max_excursion):raise RuntimeError("Plan endpoint or excursion rejected")
        duration=trajectory.points[-1].time_from_start
        seconds=duration.sec+duration.nanosec/1e9
        if not 0<seconds<=120:raise RuntimeError("Invalid trajectory duration")
        peak=max([abs(v) for p in trajectory.points for v in p.velocities]+[0])
        scale=max(1.,4/seconds,peak/math.radians(2))
        for point in trajectory.points:
            ns=round((point.time_from_start.sec+point.time_from_start.nanosec/1e9)*scale*1e9)
            point.time_from_start.sec=ns//1000000000
            point.time_from_start.nanosec=ns%1000000000
            point.velocities=[v/scale for v in point.velocities]
            point.accelerations=[a/scale**2 for a in point.accelerations]
        view=DisplayTrajectory()
        view.trajectory_start=req.start_state
        view.trajectory=[result.trajectory]
        display.publish(view)
        emit("plan",ok=True,points=len(trajectory.points),duration_s=seconds*scale,max_excursion_deg=math.degrees(excursion),goal_error_deg=math.degrees(goal_error))
        if not command.get("execute"):
            emit("result",ok=True,moved=False,plan_only=True)
            return
        spin_for(.5)
        actual=state(True)
        if max(abs(actual[n]-first[n]) for n in names)>.008:raise RuntimeError("Arm drifted from planned start")
        if not action.wait_for_server(timeout_sec=3):raise RuntimeError("Execution action unavailable")
        execution_goal=ExecuteTrajectory.Goal(trajectory=result.trajectory)
        # Retain the future so a late acceptance can still be cancelled.
        accepting=action.send_goal_async(execution_goal)
        executing=True
        handle=wait(accepting,5)
        if not handle.accepted:raise RuntimeError("Controller rejected trajectory")
        completion=wait(handle.get_result_async(),seconds*scale+12)
        if completion.status!=4 or completion.result.error_code.val!=1:raise RuntimeError("Execution did not succeed")
        stable=None
        until=time.monotonic()+8
        while time.monotonic()<until:
            rclpy.spin_once(node,timeout_sec=.05)
            actual=state()
            error=max(abs(actual[n]-target[n]) for n in names)
            if error<math.radians(.25):
                stable=stable or time.monotonic()
                if time.monotonic()-stable>.5:
                    executing=False
                    emit("result",ok=True,moved=True,max_error_deg=math.degrees(error),actual_deg=[round(math.degrees(actual[n]),3) for n in names])
                    return
            else:stable=None
        raise RuntimeError("Real joint feedback did not reach saved pose")
    except Exception as exc:
        if executing:
            executing=False
            if handle is None and 'accepting' in locals():
                try:handle=wait(accepting,5)
                except Exception:pass
            if handle is not None and handle.accepted:
                try:
                    executing=False
                    cancelled=wait(handle.cancel_goal_async(),3)
                    emit("cancel",requested=True,accepted=bool(cancelled.goals_canceling))
                except Exception as cancel_error:emit("cancel",requested=True,error=str(cancel_error))
            for client,request in [(gate,SetBool.Request(data=False)),(stop,Empty.Request())]:
                try:
                    if client.service_is_ready():
                        response=wait(client.call_async(request),3)
                        emit("stop",service=client.srv_name,response=str(response))
                except Exception as stop_error:emit("stop",error=str(stop_error))
        emit("result",ok=False,error=str(exc))
    finally:
        node.destroy_node()
        rclpy.shutdown()


def local():
    import argparse
    import queue
    from pathlib import Path
    from app import SSHBridge
    parser=argparse.ArgumentParser()
    parser.add_argument("--execute",action="store_true")
    parser.add_argument("--record",required=True)
    parser.add_argument("--reviewed-excursion-deg",type=float,default=10,
                        help="Explicit supervised joint excursion budget, up to 120 degrees")
    args=parser.parse_args()
    saved=json.loads(Path(args.record).read_text(encoding="utf-8"))
    target=dict(zip(saved["joint_names"],saved["joint_rad"]))
    events=queue.Queue()
    bridge=SSHBridge(events,source_path=Path(__file__))
    bridge.start("192.168.10.45","dog","/home/dog/agx_arm_ws")
    try:
        bridge.send({"execute":args.execute,"target":target,
                     "reviewed_excursion_deg":args.reviewed_excursion_deg})
        deadline=time.monotonic()+170
        while time.monotonic()<deadline:
            try:event=events.get(timeout=5)
            except queue.Empty:continue
            print(json.dumps(event,ensure_ascii=False),flush=True)
            if event.get("type")=="result":return 0 if event.get("ok") else 1
            if event.get("type")=="disconnected":return 1
        raise TimeoutError("Return operation timed out")
    finally:bridge.close()


if __name__=="__main__":
    if sys.platform=="win32":sys.exit(local())
    else:remote()
