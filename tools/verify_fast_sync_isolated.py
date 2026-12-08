"""Exercise the real ROS trajectory controllers in isolated domain 177, without a driver."""
import os
assert os.environ.get('ROS_DOMAIN_ID') == '177', 'isolated ROS domain required'
assert os.environ.get('ROS_LOCALHOST_ONLY') == '1', 'localhost only required'
import json, subprocess, time, tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_srvs.srv import SetBool
from moveit_msgs.srv import GetStateValidity
from agx_arm_bridge.planning_lifecycle import PlanningLifecycle
from agx_arm_bridge.arm_bridge import JOINT_LIMITS

def main():
    names = [*JOINT_LIMITS, 'gripper']
    q = {n:(lo+hi)/2 for n,(lo,hi) in JOINT_LIMITS.items()}
    q['gripper'] = .02
    xml = ['<robot name="isolated_sync"><link name="base"/>']
    parent = 'base'
    for n in names:
        xml.append(f'<link name="{n}_link"/><joint name="{n}" type="prismatic">'
                   f'<parent link="{parent}"/><child link="{n}_link"/><axis xyz="1 0 0"/>'
                   '<limit lower="-10" upper="10" effort="100" velocity="10"/></joint>')
        parent = n+'_link'
    xml.append('<ros2_control name="sim" type="system"><hardware>'
               '<plugin>mock_components/GenericSystem</plugin></hardware>')
    for n in names:
        xml.append(f'<joint name="{n}"><command_interface name="position"/>'
                   '<state_interface name="position"><param name="initial_value">0</param>'
                   '</state_interface><state_interface name="velocity"/></joint>')
    xml.append('</ros2_control></robot>')
    import yaml
    config = {
        'controller_manager': {'ros__parameters': {
            'update_rate': 200,
            'arm_controller': {'type':'joint_trajectory_controller/JointTrajectoryController'},
            'gripper_controller': {'type':'joint_trajectory_controller/JointTrajectoryController'},
            'joint_state_broadcaster': {'type':'joint_state_broadcaster/JointStateBroadcaster'}}},
        'arm_controller': {'ros__parameters': {'joints':list(JOINT_LIMITS),
            'command_interfaces':['position'],'state_interfaces':['position','velocity']}},
        'gripper_controller': {'ros__parameters': {'joints':['gripper'],
            'command_interfaces':['position'],'state_interfaces':['position','velocity']}}}
    rclpy.init()
    node = Node('isolated_fast_sync_check')
    processes = []
    try:
        with tempfile.TemporaryDirectory(prefix='fast-sync-') as tmp:
            path = Path(tmp)
            (path/'controllers.yaml').write_text(yaml.safe_dump(config))
            log = (path/'controller.log').open('w+')
            controller = subprocess.Popen(['ros2','run','controller_manager','ros2_control_node',
                '--ros-args','-p','robot_description:='+''.join(xml),
                '--params-file',str(path/'controllers.yaml'),
                '-r','joint_states:=/control/joint_states'], stdout=log, stderr=log,
                start_new_session=True)
            processes.append(controller)
            for name in ['joint_state_broadcaster','arm_controller','gripper_controller']:
                result = subprocess.run(['ros2','run','controller_manager','spawner',name,
                    '--controller-manager-timeout','10'],capture_output=True,text=True,timeout=20)
                if result.returncode:
                    log.flush()
                    raise AssertionError(result.stderr+(path/'controller.log').read_text())
            gate_calls = []
            def gate(req, res):
                gate_calls.append(req.data)
                assert req.data is False, 'test must never open driver output'
                res.success = True
                return res
            node.create_service(SetBool, '/control_enable', gate)
            def valid(req, res):
                assert 'gripper' in req.robot_state.joint_state.name
                res.valid = True
                return res
            node.create_service(GetStateValidity, '/check_state_validity', valid)
            arm = NS(effector_type='agx_gripper',recovery_active=True,
                stop_verifying=False,hold_active=False,busy=False,arm_action_active=False,
                gripper_action_active=False,servo_driver_active=False,
                ready_for_reseed=lambda:True,_healthy=lambda:dict(q),_gripper_ready=Mock(),
                receive=Mock(),cartesian_service=Mock(),joint_plan_client=Mock(),
                execute_action=Mock(),create_client=node.create_client,
                control_joints=None,control_joints_at=0.,
                gate_service=node.create_client(SetBool,'/control_enable'))
            def feedback(msg):
                arm.control_joints=msg
                arm.control_joints_at=time.monotonic()
            node.create_subscription(JointState,'/control/joint_states',feedback,10)
            lifecycle = PlanningLifecycle(arm, launch=Mock(side_effect=AssertionError('restart')),
                managed=lambda:True,publisher_factory=node.create_publisher)
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                rclpy.spin_once(node,timeout_sec=.02)
                if arm.gate_service.service_is_ready() and arm.control_joints:
                    break
            durations=[]
            for attempt in range(3):
                q['joint1'] += .01
                q['gripper'] += .001
                start=time.monotonic()
                lifecycle.request_planning_sync(return_guard=lambda:None)
                while time.monotonic()-start<5:
                    rclpy.spin_once(node,timeout_sec=.005)
                    lifecycle.process_arm_launches()
                    if not arm.planning_sync_pending:
                        break
                assert not arm.planning_sync_pending and arm.planning_sync_error is None, arm.planning_sync_error
                actual=dict(zip(arm.control_joints.name,arm.control_joints.position))
                assert all(abs(actual[n]-q[n])<.0002 for n in names)
                assert controller.poll() is None
                durations.append(round((time.monotonic()-start)*1000))
            assert gate_calls == [False]*3
            print(json.dumps({'PASS':True,'controller':'real JointTrajectoryController + mock hardware',
                              'sync_ms':durations,'output_gate_opened':False,
                              'production_domain_used':False}))
    finally:
        import signal
        for process in processes:
            if process.poll() is None:
                os.killpg(process.pid,signal.SIGTERM)
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid,signal.SIGKILL)
                    process.wait(timeout=5)
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()
