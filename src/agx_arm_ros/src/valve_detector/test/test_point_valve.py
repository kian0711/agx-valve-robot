import unittest
from unittest.mock import patch
from types import SimpleNamespace
from valve_detector.point_valve_task import PointValveTask,validate_valve

CONFIG={'enabled':True,'torque_stop_nm':2}
class FakeArm:
    def __init__(self):self.p=[.1,.2,.3];self.sent=[]
    def workflow_sample(self):return dict(p=self.p,fresh=True,error=0)
    def submit(self,d):self.sent.append(d)
class SequenceTests(unittest.TestCase):
    def task(self,reason='达到设定扭矩阈值'):
        arm=FakeArm();node=SimpleNamespace(arm=arm,xyz_3s=lambda:dict(ok=True,xyz={'latest_age_s':0},arm_xyz=dict(ok=True,frame_id='base_link',x=.2,y=.3,z=.4)))
        b=SimpleNamespace(node=node,camera_action=lambda a:None)
        task=PointValveTask(b);task.client='test';task.guard=arm.workflow_sample;task.cancel.wait=lambda s:False
        self.commands=[];self.moves=[]
        def motor(cmd=None,**kw):
            if cmd:self.commands.append(cmd);return {}
            return dict(active=False,enable_requested=False,connected=True,mapping_ready=True,parameters_reading=False,feedback_age_s=0,motor_id=1,master_id=0,feedback={'enabled':'stop' not in self.commands,'velocity_rad_s':0},control_owner='test',operation={'running':False,'stop_reason':reason})
        def move(target,speed):self.moves.append(target);arm.p=[v/1000 for v in target]
        task.motor=motor;task.move=move
        return task
    def run_fake(self,task):
        clock=iter(range(1000))
        with patch('valve_detector.point_valve_task.time.monotonic',side_effect=lambda:next(clock)),patch('valve_detector.point_valve_task.time.sleep'):
            task.run(validate_valve(CONFIG))
    def test_success_order_and_relative_lift(self):
        t=self.task();self.run_fake(t)
        self.assertEqual(t.snapshot()['phase'],'done')
        self.assertEqual(self.moves,[[200,300,400],[200,300,600]])
        self.assertLess(self.commands.index('enable'),self.commands.index('run_operation'))
        self.assertIn('stop',self.commands)
    def test_non_torque_stops_never_lift(self):
        for reason in ['达到最大圈数，未确认阀门到位','连续 5 秒无实际转动','人工停止','达到最长运行时间，目标未完成']:
            t=self.task(reason);self.run_fake(t)
            self.assertEqual(t.snapshot()['phase'],'failed');self.assertEqual(len(self.moves),1)
    def test_bad_calibration_never_moves_or_enables(self):
        t=self.task();t.node.xyz_3s=lambda:dict(ok=True,xyz={'latest_age_s':9},arm_xyz={'ok':False})
        self.run_fake(t);self.assertEqual(t.snapshot()['phase'],'failed');self.assertEqual(self.moves,[]);self.assertNotIn('enable',self.commands)
    def test_stop_cancels_arm_and_motor(self):
        t=self.task();t.arm_owned=t.motor_owned=True;t.stop()
        self.assertTrue(t.cancel.is_set());self.assertEqual(t.node.arm.sent[-1]['cmd'],'stop');self.assertIn('stop',self.commands)
    def test_config_rejects_unsafe_values(self):
        for k,v in [('torque_stop_nm',None),('torque_stop_nm',0),('rpm',75),('duration_s',float('nan')),('direction','bad'),('speed_mm_s',0)]:
            with self.assertRaises(ValueError):validate_valve(dict(CONFIG,**{k:v}))
        self.assertEqual(validate_valve(None),{'enabled':False})
    def test_real_guard_rejects_motion_and_stale_pose(self):
        import time
        t=self.task();t.guard=PointValveTask.guard.__get__(t)
        base=dict(connected=True,estop={'available':True,'active':False},nav_serial={'active':False},pose={'x':0,'y':0,'yaw':0,'time':time.time()})
        t.bridge.chassis_state=lambda **kwargs:base
        t.guard();base['pose']['x']=.1
        with self.assertRaisesRegex(ValueError,'位姿'):t.guard()
        base['pose']['x']=0;base['pose']['time']=0
        with self.assertRaisesRegex(ValueError,'不新鲜'):t.guard()
    def test_profile_requires_recognition_pose(self):
        from valve_detector.dog_ops_workflow import validate_profile
        profile={'name':'test','map_id':1,'points':[{'waypoint_id':1,'valve':CONFIG}]}
        with self.assertRaises(ValueError):validate_profile(profile)
        profile['points'][0].update(camera={'start':True},arm={'action':'saved_pose','pose_name':'阀门识别位置'})
        self.assertTrue(validate_profile(profile)['points'][0]['valve']['enabled'])

if __name__=='__main__':unittest.main()
