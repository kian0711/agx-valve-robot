import importlib.util
from pathlib import Path
import math
import sys
from types import ModuleType,SimpleNamespace as S
import time
import unittest

package=ModuleType('policy_test');package.__path__=[];sys.modules['policy_test']=package
spec=importlib.util.spec_from_file_location('policy_test.limit_recovery',Path(__file__).with_name('limit_recovery.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
limits={'joint1':(-1.,1.),'joint2':(-2.,2.)}
bridge=ModuleType('policy_test.arm_bridge');bridge.JOINT_LIMITS=limits;sys.modules['policy_test.arm_bridge']=bridge

class Tests(unittest.TestCase):
    def test_nearest_target_changes_only_affected_joint(self):
        q={'joint1':1.001,'joint2':.4};target=m.retreat_target(q,limits)
        self.assertAlmostEqual(target['joint1'],1-math.radians(.25));self.assertEqual(target['joint2'],.4)
    def test_large_overshoot_still_has_diagnostic_nearest_target(self):
        self.assertAlmostEqual(m.retreat_target({'joint1':1.2,'joint2':.4},limits)['joint1'],1-math.radians(.25))
    def test_in_range_no_recovery(self):self.assertIsNone(m.retreat_target({'joint1':0.,'joint2':.4},limits))
    def test_invalid_feedback_blocks(self):
        with self.assertRaises(ValueError):m.retreat_target({'joint1':float('nan'),'joint2':.4},limits)
    def test_outside_motion_blocked_and_target_reported(self):
        node=S(joints=S(name=list(limits),position=[1.001,.4]),joints_at=time.monotonic(),limit_recovery={'phase':'idle'})
        with self.assertRaises(ValueError):m.LimitRecovery.assert_limits_ready(node)
        self.assertIn('joint1',node.limit_recovery['nearest_target_deg'])
    def test_other_joint_motion_rejected(self):
        trajectory=S(joint_names=list(limits),points=[S(positions=[.99,.5])])
        with self.assertRaises(ValueError):m.validate_retreat_path(trajectory,{'joint1':1.,'joint2':.4},{'joint1':.98,'joint2':.4})
    def test_outward_motion_rejected(self):
        trajectory=S(joint_names=list(limits),points=[S(positions=[1.01,.4])])
        with self.assertRaises(ValueError):m.validate_retreat_path(trajectory,{'joint1':1.,'joint2':.4},{'joint1':.98,'joint2':.4})
    def test_valid_retreat(self):
        tr=S(joint_names=list(limits),points=[S(positions=[1.,.4]),S(positions=[.99,.4]),S(positions=[.98,.4])])
        m.validate_retreat_path(tr,{'joint1':1.,'joint2':.4},{'joint1':.98,'joint2':.4})
if __name__=='__main__':unittest.main()
