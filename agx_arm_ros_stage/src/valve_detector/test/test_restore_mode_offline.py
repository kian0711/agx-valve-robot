"""Exercise the actual driver callback with SDK doubles, no ROS or CAN."""
import ast
from pathlib import Path
from types import SimpleNamespace as S
import unittest
import time
import sys
sys.path.insert(0,str(source_root := Path(__file__).resolve().parents[2]/'agx_arm_ctrl'))
from agx_arm_ctrl.teach_guard import check_leader_still

source=Path(__file__).resolve().parents[2]/'agx_arm_ctrl/agx_arm_ctrl/agx_arm_ctrl_single_node.py'
tree=ast.parse(source.read_text(encoding='utf-8'))
method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_drag_teach_callback')
namespace={'time':time,'Bool':lambda **kw:S(**kw),'check_leader_still':check_leader_still}
exec(compile(ast.Module(body=[method],type_ignores=[]),str(source),'exec'),namespace)

class Fake:
    def __init__(self,moving=False):self.calls=[];self.mode=6;self.moving=moving
    def is_ok(self):return True
    def get_joint_angles(self):return S(hz=200,timestamp=time.time())
    def get_motor_states(self,i):return S(msg=S(velocity=.2 if self.moving else 0))
    def get_arm_status(self):return S(hz=200,msg=S(ctrl_mode=self.mode,arm_status=0,motion_status=0))
    def set_normal_mode(self):self.calls.append('normal')
    def set_leader_mode(self):self.calls.append('leader')
    def set_motion_mode(self,mode):self.calls.append(mode);self.mode=1

class Tests(unittest.TestCase):
    def node(self,moving=False):return S(servo_active=False,is_nero=True,agx_arm=Fake(moving),arm_joint_count=7,control_enabled=True,drag_teach_active=True,drag_teach_pub=S(publish=lambda msg:None))
    def test_switch_only_and_verified(self):
        node=self.node();result=namespace['_drag_teach_callback'](node,S(data=False),S())
        self.assertTrue(result.success);self.assertEqual(node.agx_arm.calls,['normal','j'])
        self.assertFalse(node.control_enabled);self.assertFalse(node.drag_teach_active)
    def test_moving_exit_does_not_change_mode(self):
        node=self.node(True);result=namespace['_drag_teach_callback'](node,S(data=False),S())
        self.assertFalse(result.success);self.assertEqual(node.agx_arm.calls,[])

    def test_leader_only_exit_restores_normal_feedback(self):
        node=self.node();arm=node.agx_arm
        arm.get_joint_angles=lambda: S(hz=200,timestamp=time.time()) if arm.calls else None
        arm.get_leader_joint_angles=lambda:S(hz=200,timestamp=time.time(),msg=[0.]*7)
        arm.get_arm_status=lambda:S(hz=200,msg=S(ctrl_mode=arm.mode,arm_status=0,motion_status=0,err_status=0,communication_status_joint=[False]*7))
        result=namespace['_drag_teach_callback'](node,S(data=False),S())
        self.assertTrue(result.success);self.assertEqual(arm.calls,['normal','j'])
        self.assertFalse(node.control_enabled)

    def test_missing_feedback_rejects_without_mode_write(self):
        node=self.node();node.agx_arm.get_joint_angles=lambda:None
        node.agx_arm.get_leader_joint_angles=lambda:None
        result=namespace['_drag_teach_callback'](node,S(data=False),S())
        self.assertFalse(result.success);self.assertEqual(node.agx_arm.calls,[])

if __name__=='__main__':unittest.main()
