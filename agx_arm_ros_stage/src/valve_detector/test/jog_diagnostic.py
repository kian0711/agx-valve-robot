"""Read-only live Cartesian planning diagnostic; never executes a trajectory."""
import copy
import json
import math
import time
import urllib.request
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from geometry_msgs.msg import PoseStamped
from moveit_msgs.msg import RobotState
from moveit_msgs.srv import GetStateValidity, GetPositionFK, GetCartesianPath
from valve_detector.arm_bridge import jog_target


def main():
    rclpy.init()
    n = Node('jog_planning_diagnostic')
    data = {}
    n.create_subscription(JointState, '/feedback/joint_states', lambda m: data.update(joints=m), 10)
    n.create_subscription(PoseStamped, '/feedback/tcp_pose', lambda m: data.update(pose=m), 10)
    deadline = time.monotonic()+5
    while len(data) < 2 and time.monotonic() < deadline:
        rclpy.spin_once(n, timeout_sec=.1)
    if len(data) != 2:
        print('DIRECT_FEEDBACK_KEYS', list(data), flush=True)
        telemetry = json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status'))['telemetry']
        assert telemetry['fresh'], 'Missing fresh feedback'
        joints = JointState()
        joints.name = list(telemetry['joints'])
        joints.position = list(telemetry['joints'].values())
        pose = PoseStamped()
        pose.pose.position.x,pose.pose.position.y,pose.pose.position.z = telemetry['p']
        pose.pose.orientation.x,pose.pose.orientation.y,pose.pose.orientation.z,pose.pose.orientation.w = telemetry['q']
        data = {'joints': joints, 'pose': pose}
    state = RobotState()
    state.joint_state = data['joints']
    def call(kind, name, req):
        c = n.create_client(kind, name)
        assert c.wait_for_service(timeout_sec=5), name
        f = c.call_async(req)
        rclpy.spin_until_future_complete(n, f, timeout_sec=10)
        assert f.done(), name
        return f.result()
    valid = call(GetStateValidity, '/check_state_validity', GetStateValidity.Request(robot_state=state, group_name='arm'))
    print('STATE_VALID', valid.valid, [(c.contact_body_1, c.contact_body_2) for c in valid.contacts], flush=True)
    fkreq = GetPositionFK.Request()
    fkreq.header.frame_id = 'base_link'
    fkreq.fk_link_names = ['tcp_link']
    fkreq.robot_state = state
    fk = call(GetPositionFK, '/compute_fk', fkreq)
    pose = data['pose'].pose
    if fk.pose_stamped:
        p = fk.pose_stamped[0].pose.position
        print('FK_VS_SDK_MM', math.dist([p.x,p.y,p.z], [pose.position.x,pose.position.y,pose.position.z])*1000, flush=True)
    for axis in range(3):
        for direction in (-1,1):
            for step in (2.,30.):
                target = jog_target([pose.position.x,pose.position.y,pose.position.z],
                                    [pose.orientation.x,pose.orientation.y,pose.orientation.z,pose.orientation.w], axis,direction,step,1.)
                goal = copy.deepcopy(pose)
                goal.position.x, goal.position.y, goal.position.z = target['p']
                req = GetCartesianPath.Request()
                req.header.frame_id = 'base_link'
                req.start_state = state
                req.group_name = 'arm'
                req.link_name = 'tcp_link'
                req.waypoints = [goal]
                req.max_step = .001
                req.avoid_collisions = True
                req.max_velocity_scaling_factor = .1
                req.max_acceleration_scaling_factor = .1
                result = call(GetCartesianPath, '/compute_cartesian_path', req)
                print('PATH', axis,direction,step,'fraction',round(result.fraction,4),'code',result.error_code.val,flush=True)
    n.destroy_node()
    rclpy.shutdown()

if __name__ == '__main__':
    main()
