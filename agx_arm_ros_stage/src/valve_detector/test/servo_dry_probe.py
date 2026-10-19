"""Drive an isolated Servo calculation node; output has no hardware subscriber."""
import math
import time
import rclpy
from rclpy.node import Node
from control_msgs.msg import JointJog
from trajectory_msgs.msg import JointTrajectory
from std_srvs.srv import Trigger
from std_msgs.msg import Int8


def main():
    rclpy.init()
    n=Node('isolated_servo_probe')
    frames=[];statuses=[]
    n.create_subscription(JointTrajectory,'/agx_servo_check/trajectory',lambda msg:frames.append(msg),10)
    n.create_subscription(Int8,'/agx_servo_check/status',lambda msg:statuses.append(msg.data),10)
    pub=n.create_publisher(JointJog,'/agx_servo_check/delta_joint_cmds',1)
    for service in ('start_servo','unpause_servo'):
        client=n.create_client(Trigger,'/agx_servo_check/'+service)
        assert client.wait_for_service(timeout_sec=20),service
        future=client.call_async(Trigger.Request())
        rclpy.spin_until_future_complete(n,future,timeout_sec=10)
        assert future.done() and future.result().success,service
    def run(velocity,duration):
        end=time.monotonic()+duration
        while time.monotonic()<end:
            msg=JointJog()
            msg.header.stamp=n.get_clock().now().to_msg()
            msg.joint_names=['joint1']
            msg.velocities=[velocity]
            pub.publish(msg)
            rclpy.spin_once(n,timeout_sec=.02)
            time.sleep(.01)
    run(math.radians(1.),.6)
    moving=list(frames)
    frames.clear()
    run(0.,.6)
    max_moving=max((max(abs(v) for v in msg.points[0].velocities) for msg in moving if msg.points and len(msg.points[0].velocities)),default=0.)
    max_stopped=max((max(abs(v) for v in msg.points[0].velocities) for msg in frames[-5:] if msg.points and len(msg.points[0].velocities)),default=0.)
    print('DRY_FRAMES',len(moving),'MAX_VEL',max_moving,'STOPPED_VEL',max_stopped,'STATUS',sorted(set(statuses)),flush=True)
    assert len(moving)>3 and max_moving>0,'No continuous dry trajectory generated'
    assert max_stopped < .001,'Zero command did not stop the dry output'
    n.destroy_node();rclpy.shutdown()


if __name__=='__main__':main()
