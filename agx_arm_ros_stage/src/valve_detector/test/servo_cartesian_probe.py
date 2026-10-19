"""Read-only Cartesian Servo test: output goes to an isolated, unwired topic."""
import time
import rclpy
from rclpy.node import Node
from geometry_msgs.msg import TwistStamped
from trajectory_msgs.msg import JointTrajectory
from std_msgs.msg import Int8
from std_srvs.srv import Trigger


def main():
    rclpy.init();n=Node('isolated_cartesian_probe')
    frames=[];statuses=[]
    n.create_subscription(JointTrajectory,'/agx_servo_check/trajectory',lambda m:frames.append(m),10)
    n.create_subscription(Int8,'/agx_servo_check/status',lambda m:statuses.append(m.data),10)
    pub=n.create_publisher(TwistStamped,'/agx_servo_check/delta_twist_cmds',1)
    for service in ('start_servo','unpause_servo'):
        c=n.create_client(Trigger,'/agx_servo_check/'+service)
        assert c.wait_for_service(timeout_sec=20)
        f=c.call_async(Trigger.Request());rclpy.spin_until_future_complete(n,f,timeout_sec=10)
        assert f.done() and f.result().success
    def send(axis,value,duration):
        end=time.monotonic()+duration
        while time.monotonic()<end:
            m=TwistStamped();m.header.stamp=n.get_clock().now().to_msg();m.header.frame_id='base_link'
            v=m.twist.linear if axis<3 else m.twist.angular
            setattr(v,('x','y','z')[axis%3],value)
            pub.publish(m);rclpy.spin_once(n,timeout_sec=.02);time.sleep(.01)
    for axis in range(6):
        frames.clear();statuses.clear()
        send(axis,.002 if axis<3 else .01,.5)
        velocity=max((max((abs(v) for v in m.points[0].velocities),default=0.) for m in frames if m.points),default=0.)
        print('AXIS',axis,'FRAMES',len(frames),'MAX_VEL',velocity,'STATUS',sorted(set(statuses)),flush=True)
        send(axis,0.,.25)
    n.destroy_node();rclpy.shutdown()

if __name__=='__main__':main()
