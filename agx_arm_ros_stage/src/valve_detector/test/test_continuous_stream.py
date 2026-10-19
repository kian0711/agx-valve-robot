"""Check sustained velocity output and zero-on-release with mocked publishers."""
import time
import unittest
from types import SimpleNamespace as S
from builtin_interfaces.msg import Time
from valve_detector.continuous_jog import ContinuousJog


class Recorder:
    def __init__(self):self.messages=[]
    def publish(self,m):self.messages.append(m)

class StopBase:
    def _stop(self,message):
        self.hold_active=False
        self.busy=None
        self.last_stop=message

class StreamDouble(ContinuousJog,StopBase):
    def __init__(self,joint=False):
        now=time.monotonic()
        self.continuous_active=True
        self.continuous_starting=False
        self.continuous_report={}
        self.joints=None
        self.hold_active=True
        self.hold_seq=1
        self.owner='operator'
        self.cancelled=False
        self.hold_heartbeat_at=self.hold_started_at=self.tcp_at=self.joints_at=self.status_at=now
        self.hold_joint_name='joint1' if joint else None
        self.hold_axis=0
        self.hold_direction=1
        self.stream_linear=.005
        self.stream_angular=.05
        self.twist_pub=Recorder();self.jog_pub=Recorder();self.lease_pub=Recorder()
        self.stop_futures=[]
        self.gates=[]
        self.servo_driver=S(service_is_ready=lambda:True,call_async=lambda req:self.gates.append(req.data))
        self.servo_pause=S(service_is_ready=lambda:True,call_async=lambda req:None)
        self.busy='servoing'

    def sequence_cancelled(self,client,seq):return self.cancelled
    def get_clock(self):return S(now=lambda:S(to_msg=lambda:Time()))


class ContinuousTests(unittest.TestCase):
    def test_cartesian_output_does_not_wait_for_arrival(self):
        n=StreamDouble()
        for _ in range(10):n._continuous_tick()
        self.assertEqual(len(n.twist_pub.messages),10)
        self.assertTrue(all(m.twist.linear.x==.005 for m in n.twist_pub.messages))

    def test_joint_output_is_sustained(self):
        n=StreamDouble(joint=True)
        for _ in range(10):n._continuous_tick()
        self.assertEqual(len(n.jog_pub.messages),10)
        self.assertTrue(all(list(m.joint_names)==['joint1'] and list(m.velocities)==[.05] for m in n.jog_pub.messages))

    def test_release_publishes_zero_and_closes_driver(self):
        n=StreamDouble()
        n.cancelled=True
        n._continuous_tick()
        self.assertFalse(n.continuous_active)
        self.assertFalse(n.hold_active)
        self.assertEqual(n.gates,[False])
        self.assertFalse(n.lease_pub.messages[-1].data)
        self.assertEqual(list(n.jog_pub.messages[-1].velocities),[0.]*7)
        self.assertEqual(n.twist_pub.messages[-1].twist.linear.x,0.)

    def test_connection_loss_also_stops(self):
        n=StreamDouble()
        n.hold_heartbeat_at-=1
        n._continuous_tick()
        self.assertFalse(n.continuous_active)
        self.assertEqual(n.gates,[False])


if __name__=='__main__':unittest.main()
