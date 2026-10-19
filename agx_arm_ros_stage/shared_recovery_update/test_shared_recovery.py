import ast
import math
from pathlib import Path
import threading
import time
from types import SimpleNamespace as S, MethodType
import unittest

source=Path(__file__).with_name('dog_ops_bridge.py')
tree=ast.parse(source.read_text(encoding='utf-8'))
names={'_recover_arm_planned','_check_recovery_session','cancel_recovery','recovery_heartbeat','recovery_status'}
methods=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in names]
ns={'time':time,'math':math,'Path':Path,'boot_status':lambda:{'ready':True}}
exec(compile(ast.Module(body=methods,type_ignores=[]),str(source),'exec'),ns)

class Tests(unittest.TestCase):
    def node(self):
        target={f'joint{i}':i/10 for i in range(1,8)}
        n=S(recovery={'active':True,'phase':'recovering','pose_id':'handle_horizontal','name':'水平按把手','speed_deg_s':10.,'client':'test','seq':3},
            _recovery_target=target,_recovery_seen=time.monotonic(),_recovery_cancelled={},_recovery_cancel=threading.Event(),
            node=S(arm=S(recovery_active=True)),_retract_process=S(poll=lambda:0,returncode=0),sent=[])
        n._launch_return=lambda path,speed,pose:n.sent.append((speed,pose))
        n.arm_action=lambda cmd:n.sent.append(cmd)
        n.arm_status=lambda:{'telemetry':{'fresh':True,'joints':dict(target)},'execution_ready':True,'travel_ready':False}
        for name in names:setattr(n,name,MethodType(ns[name],n))
        return n

    def test_named_pose_completion_does_not_require_initial_pose(self):
        n=self.node();n._recover_arm_planned()
        self.assertEqual(n.sent,[(10.,'handle_horizontal')]);self.assertEqual(n.recovery['phase'],'done')
        self.assertFalse(n.node.arm.recovery_active)

    def test_wrong_actual_target_is_rejected(self):
        n=self.node();n.arm_status=lambda:{'telemetry':{'fresh':True,'joints':{}},'execution_ready':True}
        n._recover_arm_planned();self.assertEqual(n.recovery['phase'],'failed')

    def test_expired_heartbeat_prevents_launch(self):
        n=self.node();n._recovery_seen-=2;n._recover_arm_planned()
        self.assertEqual(n.sent,[]);self.assertEqual(n.recovery['phase'],'failed')

    def test_cancelled_sequence_prevents_launch(self):
        n=self.node();n.cancel_recovery({'client':'test','seq':3});n._recover_arm_planned()
        self.assertEqual(n.sent,['stop']);self.assertEqual(n.recovery['phase'],'failed')

    def test_old_stop_does_not_cancel_new_recovery(self):
        n=self.node();n.cancel_recovery({'client':'test','seq':2})
        self.assertFalse(n._recovery_cancel.is_set());self.assertEqual(n.sent,[])

    def test_heartbeat_from_other_client_cannot_extend(self):
        n=self.node();before=n._recovery_seen;n.recovery_heartbeat('other',3)
        self.assertEqual(before,n._recovery_seen)

    def test_completed_message_reflects_current_target(self):
        n=self.node();n.recovery.update(phase='done',active=False,message='完成')
        n.arm_status=lambda:{'telemetry':{'fresh':True,'joints':{}},'execution_ready':True}
        status=n.recovery_status();self.assertFalse(status['target_reached']);self.assertIn('当前已离开',status['message'])

if __name__=='__main__':unittest.main()
