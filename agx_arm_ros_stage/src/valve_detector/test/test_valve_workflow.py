import math
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from valve_detector.valve_workflow import ValveWorkflow, rotation_target


def result(data): return {'code':0,'data':data}


class FakeArm:
    def __init__(self):
        self.workflow_owner=None;self.workflow_stop_reason=None;self.workflow_event_cursor=0;self.workflow_events=[]
        self.sample={'fresh':True,'error':0,'busy':None,'execution_ready':True,'p':[.1,0,.4],'q':[0,0,0,1],
            'effort_valid':True,'effort_nm':{str(i):.1 for i in range(7)},
            'gripper':{'fresh':True,'width_mm':10,'busy':False}}
        self.commands=[]
    def _healthy(self): return {}
    def workflow_sample(self): return self.sample.copy()
    def submit(self, data):
        self.commands.append(data)
        self.workflow_event_cursor+=1
        event={'type':'plan' if data['cmd']=='workflow_plan' else 'execute','ok':True}
        self.workflow_events.append((self.workflow_event_cursor,event))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.arm=FakeArm();self.client=Mock()
        self.client.waypoints.return_value=result([{'id':7,'point':{'x':1.,'y':2.},'distance_tolerance':.1}])
        self.client.nav_state.return_value=result({'map_id':2,'running':True,'estop':{'available':True,'active':False}})
        self.client.status_current_pose.return_value=result({'x':1.,'y':2.,'yaw':0.})
        self.client.nav_stop_goto_waypoint.return_value=result(None)
        chassis=SimpleNamespace(_client=lambda:self.client,command=Mock())
        self.node=SimpleNamespace(arm=self.arm,chassis=chassis,xyz_3s=Mock(return_value={'ok':True,'xyz':{'x':0.,'y':0.,'z':.5}}))
        self.flow=ValveWorkflow(self.node,Path(self.temp.name)/'profiles.json')

    def prepare(self): return self.flow.prepare({'map_id':2,'waypoint_id':7,'stationary_confirmed':True})

    def test_prepare_reads_vision_and_stops_only_base(self):
        d=self.prepare();self.assertEqual(d['phase'],'ready');self.node.xyz_3s.assert_called_once()
        self.client.nav_stop_goto_waypoint.assert_called_once();self.assertEqual(self.arm.commands,[])

    def test_wrong_point_never_starts_arm(self):
        self.client.status_current_pose.return_value=result({'x':9.,'y':9.})
        with self.assertRaises(ValueError):self.prepare()
        self.assertEqual(self.arm.commands,[])

    def test_continuous_requires_calibrated_force_threshold(self):
        self.prepare();self.flow.profile.update(center=[0,0,.4],axis=[0,0,1],step_deg=2,direction=1,calibrated=True)
        with self.assertRaises(ValueError):self.flow.command({'cmd':'continuous'})
        self.assertEqual(self.arm.commands,[])

    def test_fake_zero_effort_blocks_continuous(self):
        self.prepare();self.flow.profile.update(center=[0,0,.4],axis=[0,0,1],step_deg=2,direction=1,calibrated=True,torque_limit_nm=.2)
        self.arm.sample['effort_valid']=False
        with self.assertRaises(ValueError):self.flow.command({'cmd':'continuous'})

    def test_watchdog_stops_without_network_wait(self):
        self.prepare();self.arm.workflow_owner='job';self.flow.heartbeat_at=time.monotonic()-3
        self.flow.tick();self.assertIsNotNone(self.arm.workflow_stop_reason)
        self.assertEqual(self.flow.state['phase'],'stopped')

    def test_load_threshold_stops_before_next_move(self):
        self.prepare();self.arm.workflow_owner='job';self.flow.heartbeat_at=time.monotonic()
        self.flow.profile['torque_limit_nm']=.2;self.flow.torque_baseline={str(i):0. for i in range(7)}
        self.arm.sample['effort_nm']['0']=.3;self.flow.tick()
        self.assertEqual(self.flow.state['phase'],'stopped');self.assertEqual(self.arm.commands,[])

    def test_chassis_drift_blocks_action(self):
        self.prepare();self.client.status_current_pose.return_value=result({'x':1.02,'y':2.,'yaw':0.})
        with self.assertRaises(ValueError):self.flow.command({'cmd':'step','index':0})

    def test_motion_ack_without_real_rotation_is_failure(self):
        self.prepare();self.flow.profile.update(center=[0,0,.4],axis=[0,0,1],step_deg=2,direction=1,calibrated=True)
        self.arm.workflow_owner='job';self.flow.heartbeat_at=time.monotonic();self.flow._run({'cmd':'turn'},1)
        self.assertEqual(self.flow.state['phase'],'stopped');self.assertEqual(self.flow.state['total_degrees'],0)

    def test_saved_pose_does_not_move_robot(self):
        self.prepare();self.flow.command({'cmd':'capture','kind':'move','label':'退出'})
        self.assertEqual(self.arm.commands,[]);self.assertEqual(len(self.flow.profile['steps']),1)

    def test_stopped_job_keeps_base_interlock(self):
        self.prepare();self.flow.stop()
        with self.assertRaises(ValueError):self.flow.navigation_guard({'cmd':'goto'})

    def test_finish_requires_release_confirmation(self):
        self.prepare()
        with self.assertRaises(ValueError):self.flow.command({'cmd':'finish'})
        self.flow.command({'cmd':'finish','retreated_confirmed':True})
        self.assertFalse(self.flow.prepared)

    def test_rotation_follows_wheel_arc(self):
        target=rotation_target({'p':[1,0,0],'q':[0,0,0,1]},[0,0,0],[0,0,1],90)
        self.assertAlmostEqual(target['p'][0],0);self.assertAlmostEqual(target['p'][1],1)
        self.assertAlmostEqual(target['q'][2],math.sqrt(.5))


if __name__=='__main__':unittest.main()
