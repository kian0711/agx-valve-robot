"""Read-only full Cartesian path check. Never sends execution or CAN commands."""
import json
import math
import sys
import time

def remote():
    import rclpy
    from geometry_msgs.msg import Pose,PoseStamped
    from sensor_msgs.msg import JointState
    from moveit_msgs.srv import GetCartesianPath
    rclpy.init();node=rclpy.create_node('nero_tcp_offset_plan_only');feedback={}
    def receive(key,msg):feedback[key]=(msg,time.monotonic())
    node.create_subscription(JointState,'/feedback/joint_states',lambda msg:receive('joints',msg),10)
    node.create_subscription(PoseStamped,'/feedback/tcp_pose',lambda msg:receive('tcp',msg),10)
    client=node.create_client(GetCartesianPath,'/compute_cartesian_path')
    try:
        until=time.monotonic()+10
        while time.monotonic()<until:
            rclpy.spin_once(node,timeout_sec=.05)
            if all(k in feedback and time.monotonic()-feedback[k][1]<.8 for k in ['joints','tcp']):break
        if not all(k in feedback and time.monotonic()-feedback[k][1]<.8 for k in ['joints','tcp']):raise RuntimeError('Feedback missing or stale')
        command=json.loads(sys.stdin.readline())
        axis=command['axis'];offset=float(command['offset_mm'])/1000
        if axis not in ('x','y','z') or not math.isfinite(offset) or abs(offset)>.5:raise ValueError('Invalid Cartesian offset')
        start=feedback['tcp'][0].pose
        target=Pose();target.position.x=start.position.x;target.position.y=start.position.y;target.position.z=start.position.z
        setattr(target.position,axis,getattr(start.position,axis)+offset)
        target.orientation=start.orientation
        if not client.wait_for_service(timeout_sec=5):raise RuntimeError('Cartesian planning service unavailable')
        req=GetCartesianPath.Request();req.header.frame_id='base_link';req.group_name='arm';req.link_name='tcp_link'
        req.start_state.joint_state=feedback['joints'][0];req.start_state.is_diff=True
        req.waypoints=[target];req.max_step=.005;req.jump_threshold=0.;req.avoid_collisions=True
        req.max_velocity_scaling_factor=.05;req.max_acceleration_scaling_factor=.05
        future=client.call_async(req)
        rclpy.spin_until_future_complete(node,future,timeout_sec=25)
        if not future.done():raise TimeoutError('Cartesian planning timeout')
        result=future.result();tr=result.solution.joint_trajectory
        actual=dict(zip(feedback['joints'][0].name,feedback['joints'][0].position))
        largest=max([abs(q-actual[n]) for p in tr.points for n,q in zip(tr.joint_names,p.positions) if n in actual]+[0])
        print(json.dumps({'type':'preflight','execute_sent':False,'frame':'base_link',
            'start_mm':[start.position.x*1000,start.position.y*1000,start.position.z*1000],
            'target_mm':[target.position.x*1000,target.position.y*1000,target.position.z*1000],
            'fraction':result.fraction,'error_code':result.error_code.val,'points':len(tr.points),
            'max_joint_excursion_deg':math.degrees(largest),'orientation_held':True}),flush=True)
    except Exception as exc:print(json.dumps({'type':'preflight','execute_sent':False,'error':str(exc)}),flush=True)
    finally:node.destroy_node();rclpy.shutdown()

def local():
    import argparse,queue
    from pathlib import Path
    from app import SSHBridge
    parser=argparse.ArgumentParser();parser.add_argument('--axis',choices=['x','y','z'],required=True);parser.add_argument('--offset-mm',type=float,required=True)
    args=parser.parse_args();events=queue.Queue();bridge=SSHBridge(events,source_path=Path(__file__))
    bridge.start('192.168.10.45','dog','/home/dog/agx_arm_ws')
    try:
        bridge.send({'axis':args.axis,'offset_mm':args.offset_mm})
        until=time.monotonic()+45
        while time.monotonic()<until:
            try:event=events.get(timeout=2)
            except queue.Empty:continue
            if event.get('type') in ('preflight','disconnected'):
                print(json.dumps(event),flush=True);return
        raise TimeoutError('No preflight report')
    finally:bridge.close()

if __name__=='__main__':local() if sys.platform=='win32' else remote()
