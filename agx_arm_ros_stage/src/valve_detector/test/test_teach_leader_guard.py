import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as S
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'agx_arm_ctrl'))
from agx_arm_ctrl.teach_guard import check_leader_still


class Tests(unittest.TestCase):
    def check(self, speed=0., stale=False, frozen=False, fault=False):
        now=[100.]
        arm=S(get_leader_joint_angles=lambda:S(hz=200,timestamp=99. if stale else 100. if frozen else now[0],msg=[speed*(now[0]-100.)]*7),
              get_arm_status=lambda:S(hz=200,msg=S(arm_status=0,motion_status=0,err_status=int(fault),communication_status_joint=[False]*7)))
        check_leader_still(arm,7,clock=lambda:now[0],sleep=lambda dt:now.__setitem__(0,now[0]+dt))

    def test_still_updated_feedback_accepted(self):self.check()
    def test_moving_feedback_rejected(self):
        with self.assertRaises(ValueError):self.check(speed=.1)
    def test_stale_feedback_rejected(self):
        with self.assertRaises(ValueError):self.check(stale=True)
    def test_frozen_feedback_rejected(self):
        with self.assertRaises(ValueError):self.check(frozen=True)
    def test_fault_rejected(self):
        with self.assertRaises(ValueError):self.check(fault=True)


if __name__=='__main__':unittest.main()
