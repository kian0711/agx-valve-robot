"""Offline regressions for measured-start recovery and backend-owned returns."""
import importlib
import math
from pathlib import Path
import sys
import time
from types import ModuleType, SimpleNamespace as S
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
LIVE = '/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector'
package = ModuleType('return_candidate')
package.__path__ = [str(ROOT), LIVE]
sys.modules['return_candidate'] = package
saved = importlib.import_module('return_candidate.saved_pose')
recovery = importlib.import_module('return_candidate.limit_recovery')
bridge = importlib.import_module('return_candidate.dog_ops_bridge')
boot = importlib.import_module('return_candidate.boot_home')
from return_candidate.arm_bridge import JOINT_LIMITS


def fixture(lower=False):
    actual = {n: (lo+hi)/2 for n,(lo,hi) in JOINT_LIMITS.items()}
    lo,hi = JOINT_LIMITS['joint4']
    actual['joint4'] = lo-math.radians(.077) if lower else hi+math.radians(.077)
    target = recovery.retreat_target(actual, JOINT_LIMITS)
    points = []
    for i in range(11):
        points.append(S(positions=[actual[n]+(target[n]-actual[n])*i/10 for n in JOINT_LIMITS],
                        velocities=[0.]*7, accelerations=[0.]*7,
                        time_from_start=S(sec=i, nanosec=0)))
    return S(joint_names=list(JOINT_LIMITS), points=points), actual, target


def check(tr, actual, target, inward=True):
    return saved.validate_path(tr,target,actual,JOINT_LIMITS,1.,recovery_start=inward)


class TrajectoryTests(unittest.TestCase):
    def test_measured_upper_excess_can_retreat(self):
        tr,a,t=fixture();self.assertEqual(check(tr,a,t)[1],10)

    def test_measured_lower_excess_can_retreat(self):
        tr,a,t=fixture(True);check(tr,a,t)

    def test_normal_paths_still_reject_same_start(self):
        tr,a,t=fixture()
        with self.assertRaisesRegex(ValueError,'轨迹点 0：joint4'):
            check(tr,a,t,False)

    def test_no_outward_step_allowed(self):
        tr,a,t=fixture();tr.points[1].positions[3]=a['joint4']+.00001
        with self.assertRaises(ValueError):check(tr,a,t)

    def test_cannot_cross_outside_again(self):
        tr,a,t=fixture();tr.points[5].positions[3]=JOINT_LIMITS['joint4'][1]+.0001
        with self.assertRaises(ValueError):check(tr,a,t)

    def test_large_measured_excess_rejected(self):
        tr,a,t=fixture();a['joint4']=JOINT_LIMITS['joint4'][1]+.003
        tr.points[0].positions[3]=a['joint4']
        with self.assertRaises(ValueError):check(tr,a,t)

    def test_nonlimit_joint_cannot_go_outside(self):
        tr,a,t=fixture();tr.points[1].positions[0]=JOINT_LIMITS['joint1'][1]+.0001
        with self.assertRaises(ValueError):check(tr,a,t)

    def test_far_recovery_target_rejected(self):
        tr,a,t=fixture();t['joint4']-=.1;tr.points[-1].positions[3]=t['joint4']
        with self.assertRaises(ValueError):check(tr,a,t)

    def test_recovery_target_itself_must_be_inside(self):
        tr,a,t=fixture();t['joint4']=a['joint4']
        with self.assertRaises(ValueError):check(tr,a,t)

    def test_missing_joint_rejected(self):
        tr,a,t=fixture();tr.points[2].positions.pop()
        with self.assertRaises(ValueError):check(tr,a,t)

    def test_duplicate_joint_rejected(self):
        tr,a,t=fixture();tr.joint_names[1]=tr.joint_names[0]
        with self.assertRaises(ValueError):check(tr,a,t)

    def test_initial_pose_no_unsolicited_near_limit_retreat(self):
        a={n:(lo+hi)/2 for n,(lo,hi) in JOINT_LIMITS.items()}
        a['joint4']=math.radians(122.442)
        self.assertIsNone(recovery.retreat_target(a,JOINT_LIMITS))
        a['joint4']=JOINT_LIMITS['joint4'][1]-math.radians(.02)
        self.assertIsNotNone(recovery.retreat_target(a,JOINT_LIMITS))

    def test_normal_legal_return_still_valid(self):
        tr,a,t=fixture();a['joint4']=JOINT_LIMITS['joint4'][1]-.001
        for i,p in enumerate(tr.points):p.positions[3]=a['joint4']+(t['joint4']-a['joint4'])*i/10
        check(tr,a,t,False)


class ProcessTests(unittest.TestCase):
    def node(self):
        now=time.monotonic();stops=[]
        return S(saved_pose_active=True, saved_pose_heartbeat_at=now-50,
                 saved_pose_deadline=now+20, saved_pose_operation={'name':'初始位置'},
                 joints_at=now,status_at=now,tcp_at=now,
                 status=S(err_status=0,ctrl_mode=1,communication_status_joint=[False]*7),
                 busy='executing',_stop=stops.append),stops

    def test_browser_silence_does_not_stop_automatic_return(self):
        n,stops=self.node();saved.SavedPoseControl.tick_saved_pose(n)
        self.assertEqual(stops,[])

    def test_fault_still_stops(self):
        n,stops=self.node();n.status.err_status=1;saved.SavedPoseControl.tick_saved_pose(n)
        self.assertEqual(len(stops),1)

    def test_feedback_loss_still_stops(self):
        n,stops=self.node();n.joints_at-=2;saved.SavedPoseControl.tick_saved_pose(n)
        self.assertEqual(len(stops),1)

    def test_timeout_still_stops(self):
        n,stops=self.node();n.saved_pose_deadline-=50;saved.SavedPoseControl.tick_saved_pose(n)
        self.assertEqual(len(stops),1)

    def test_shared_return_ignores_old_browser_heartbeat(self):
        n=S(recovery={'client':'browser','seq':7},_recovery_cancelled={},_recovery_seen=time.monotonic()-50)
        bridge.DogOpsBridge._check_recovery_session(n)

    def test_explicit_cancel_is_still_honored(self):
        import threading
        n=S(recovery={'client':'browser','seq':7},_recovery_cancelled={'browser':7},_recovery_cancel=threading.Event())
        with self.assertRaisesRegex(ValueError,'取消'):bridge.DogOpsBridge._check_recovery_session(n)
        self.assertTrue(n._recovery_cancel.is_set())

    def limit_node(self):
        n=S();recovery.LimitRecovery.init_limit_recovery(n)
        n.enabled_result=True
        for k in ('teach_active','teach_pending','reseed_required','workflow_owner','busy','hold_active','arm_action_active','gripper_action_active','gripper_busy','saved_pose_active','stop_verifying'):
            setattr(n,k,False)
        actual={k:(lo+hi)/2 for k,(lo,hi) in JOINT_LIMITS.items()}
        actual['joint4']=math.radians(122.442)
        n._healthy=lambda:actual;n.status=S(ctrl_mode=1)
        n.limit_recovery_permitted=lambda:True
        n.workflow_sample=lambda:{'execution_ready':True}
        n.hold_started_at=123.
        n.continuous_report={'seq':7,'stop_reason':'joint4 接近关节限位'}
        n.calls=[];n.start_saved_pose=lambda *a,**kw:n.calls.append((a,kw))
        n.saved_pose_operation={'phase':'planning'}
        return n

    def test_legal_pose_does_not_replay_consumed_jog_retreat(self):
        n=self.limit_node();n._limit_consumed_jog=(7,123.)
        for now in (1.,3.):
            with patch.object(recovery.time,'monotonic',return_value=now):recovery.LimitRecovery.tick_limit_recovery(n)
        self.assertEqual(n.calls,[]);self.assertEqual(n.limit_recovery['phase'],'idle')

    def test_new_limit_jog_still_arms_single_inward_recovery(self):
        n=self.limit_node()
        actual=n._healthy();actual['joint4']=JOINT_LIMITS['joint4'][1]-math.radians(.02)
        for now in (1.,3.,4.):
            with patch.object(recovery.time,'monotonic',return_value=now):recovery.LimitRecovery.tick_limit_recovery(n)
        self.assertEqual(len(n.calls),1)
        self.assertLess(n.calls[0][1]['recovery_target']['joint4'],actual['joint4'])

    def test_web_reload_does_not_retry_failed_boot_motion(self):
        calls=[]
        b=S(cleanup_boot_voice=lambda:None,arm_status=lambda:{'telemetry':{'fresh':True}},
            recovery={'active':False,'phase':'idle'},recover_arm=lambda:calls.append('motion'))
        n=boot.BootHome(S(bridge=b));saved_states=[];n.save=lambda *a,**kw:saved_states.append(a)
        with patch.object(boot,'boot_status',return_value={'phase':'failed','ready':False,'message':'EMERGENCY_STOP'}):
            n.tick()
        self.assertEqual(calls,[])
        self.assertEqual(saved_states[0][0],'failed')


if __name__=='__main__':unittest.main()
