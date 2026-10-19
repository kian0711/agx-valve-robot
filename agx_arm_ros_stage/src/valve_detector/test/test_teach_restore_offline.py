import importlib.util
from pathlib import Path
from types import SimpleNamespace as S
import unittest

p=Path(__file__).resolve().parents[2]/'agx_arm_ctrl/agx_arm_ctrl/teach_restore.py'
spec=importlib.util.spec_from_file_location('teach_restore',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Clock:
    t=100.
    def now(self):return self.t
    def sleep(self,n):self.t+=n

class Arm:
    def __init__(self,clock,stale=False,fault=False):
        self.clock=clock;self.stale=stale;self.fault=fault;self.frames=[];self.config=[]
        self._msg_mode=S(ctrl_mode=1,move_mode=4,enable_can_push=0,
            Enums=S(CtrlMode=S(CAN_CTRL=1),CanActiveMsgReporting=S(ENABLE=1,INVALID=0)))
    def _set_leader_follower_config(self,**kw):self.config.append(kw)
    def _set_mode(self):self.frames.append((self._msg_mode.ctrl_mode,self._msg_mode.move_mode,self._msg_mode.enable_can_push))
    def get_joint_angles(self):return S(hz=200,timestamp=99 if self.stale else self.clock.now(),msg=[0.]*7)
    def get_arm_status(self):return S(hz=200,timestamp=99 if self.stale else self.clock.now(),msg=S(ctrl_mode=1,arm_status=1 if self.fault else 0))

class Tests(unittest.TestCase):
    def test_sdk_error_object_not_a_numeric_fault(self):
        self.assertFalse(m.sdk_has_fault(S(arm_status=0,err_code=0,err_status=S(communication_status_joint_1=False))))
        self.assertTrue(m.sdk_has_fault(S(arm_status=0,err_code=1,err_status=S())))
    def run_restore(self,a,c):m.restore_nero_feedback(a,clock=c.now,wall=c.now,sleep=c.sleep)
    def test_restores_push_with_no_motion_command(self):
        c=Clock();a=Arm(c);self.run_restore(a,c)
        self.assertEqual(a.config,[{'linkage_config':252}]);self.assertEqual(a.frames,[(1,255,1)])
        self.assertEqual(a._msg_mode.move_mode,4);self.assertEqual(a._msg_mode.enable_can_push,0)

class GuardTests(unittest.TestCase):
    def run_restore(self,a,c):m.restore_nero_feedback(a,clock=c.now,wall=c.now,sleep=c.sleep)
    def guard(self):
        path=Path(__file__).resolve().parents[4]/'deployment/teach_exit_20261018/teach_guard.py'
        spec=importlib.util.spec_from_file_location('teach_guard_fix',path)
        guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
        return guard.check_leader_still
    def test_feedback_only_recovery_accepts_fresh_still_leader_without_normal_stream(self):
        c=Clock();arm=S(get_leader_joint_angles=lambda:S(hz=200,timestamp=c.now(),msg=[0.]*7),get_arm_status=lambda:None)
        result=self.guard()(arm,7,clock=c.now,sleep=c.sleep,feedback_restore_only=True)
        self.assertEqual(result,[0.]*7)
    def test_normal_guard_still_requires_status(self):
        c=Clock();arm=S(get_leader_joint_angles=lambda:S(hz=200,timestamp=c.now(),msg=[0.]*7),get_arm_status=lambda:None)
        with self.assertRaises(ValueError):self.guard()(arm,7,clock=c.now,sleep=c.sleep)
    def test_known_fault_blocks_feedback_recovery(self):
        c=Clock();arm=S(get_leader_joint_angles=lambda:S(hz=200,timestamp=c.now(),msg=[0.]*7),get_arm_status=lambda:S(hz=200,msg=S(arm_status=1,motion_status=0,err_status=0,communication_status_joint=[])))
        with self.assertRaises(ValueError):self.guard()(arm,7,clock=c.now,sleep=c.sleep,feedback_restore_only=True)
    def test_cached_feedback_cannot_succeed(self):
        c=Clock();a=Arm(c,stale=True)
        with self.assertRaises(ValueError):self.run_restore(a,c)
        self.assertEqual(len(a.frames),3)
    def test_fault_fails_and_restores_cache(self):
        c=Clock();a=Arm(c,fault=True)
        with self.assertRaises(ValueError):self.run_restore(a,c)
        self.assertEqual(a._msg_mode.move_mode,4);self.assertEqual(a._msg_mode.enable_can_push,0)
    def test_send_failure_preserves_cache(self):
        c=Clock();a=Arm(c)
        def fail():raise OSError('transport failure')
        a._set_mode=fail
        with self.assertRaises(OSError):self.run_restore(a,c)
        self.assertEqual(a._msg_mode.move_mode,4);self.assertEqual(a._msg_mode.enable_can_push,0)

if __name__=='__main__':unittest.main()
