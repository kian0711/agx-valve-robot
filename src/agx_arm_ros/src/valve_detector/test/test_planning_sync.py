import ast,queue,sys,types
from pathlib import Path
from unittest.mock import Mock
source=Path(__file__).with_name('web_camera_valve.py')
if not source.exists():source=Path(__file__).resolve().parents[2]/'agx_studio_web/agx_studio_web/web_camera_valve.py'
s=source.read_text(encoding='utf-8')
t=ast.parse(s);c=next(n for n in t.body if isinstance(n,ast.ClassDef) and n.name=='ValveWebNode');method=next(n for n in c.body if isinstance(n,ast.FunctionDef) and n.name=='request_planning_sync')
ns={'managed_systemd':lambda:True,'time':__import__('time'),'_exception_logger':Mock()}
exec(compile(ast.Module(body=[method],type_ignores=[]),'<sync-test>','exec'),ns)
m=types.ModuleType('std_srvs.srv');m.SetBool=types.SimpleNamespace(Request=lambda **kw:kw);sys.modules['std_srvs.srv']=m
arm=types.SimpleNamespace(recovery_active=True,stop_verifying=False,hold_active=False,busy=False,arm_action_active=False,gripper_action_active=False,servo_driver_active=False,ready_for_reseed=lambda:True,cartesian_service=Mock(),gate_service=Mock(),receive=Mock())
a=types.SimpleNamespace(arm=arm,_sync_pending=False,_arm_commands=queue.Queue())
f=ns['request_planning_sync']
try:f(a);raise AssertionError('unscoped recovery sync accepted')
except ValueError:pass
guard=Mock();f(a,return_guard=guard)
callback=arm.gate_service.call_async.return_value.add_done_callback.call_args.args[0]
callback(types.SimpleNamespace(result=lambda:types.SimpleNamespace(success=True)))
assert a._arm_commands.get_nowait()['return_guard'] is guard
assert guard.call_count==2
# Late cancellation must not enqueue sync.
a._sync_pending=False;guard=Mock();f(a,return_guard=guard);guard.side_effect=ValueError('cancelled')
callback=arm.gate_service.call_async.return_value.add_done_callback.call_args.args[0]
callback(types.SimpleNamespace(result=lambda:types.SimpleNamespace(success=True)))
assert a._arm_commands.empty() and not arm.planning_sync_pending
print('Planning sync: ownership, successful gate callback and late cancellation passed.')

# Exercise the actual fast-sync tick without ROS or device access.
methods=[n for n in c.body if isinstance(n,ast.FunctionDef) and n.name in ('_tick_fast_sync','_finish_fast_sync')]
clock=types.SimpleNamespace(monotonic=Mock(return_value=10.),time=Mock(return_value=100.))
ns['time']=clock
exec(compile(ast.Module(body=methods,type_ignores=[]),'<fast-sync-test>','exec'),ns)
class Point:
    def __init__(self):self.time_from_start=types.SimpleNamespace()
class Trajectory:pass
m=types.ModuleType('trajectory_msgs.msg');m.JointTrajectory=Trajectory;m.JointTrajectoryPoint=Point;sys.modules['trajectory_msgs.msg']=m
arm=types.SimpleNamespace(hold_active=False,busy=False,arm_action_active=False,gripper_action_active=False,servo_driver_active=False,stop_verifying=False,_healthy=Mock(return_value={'joint1':1.}),control_joints=None,control_joints_at=0.,receive=Mock(),planning_sync_pending=True)
a=types.SimpleNamespace(arm=arm,_sync_pub=Mock(),_sync_pending=True)
a._finish_fast_sync=types.MethodType(ns['_finish_fast_sync'],a)
tick=types.MethodType(ns['_tick_fast_sync'],a)
a._sync_pub.get_subscription_count.return_value=1
state={'guard':Mock(),'target':{'joint1':1.},'started':10.,'sent':None,'stable':None};a._fast_sync=state
tick();assert a._sync_pub.publish.call_count==1 and state['sent']==10.
arm.control_joints=types.SimpleNamespace(name=['joint1'],position=[1.]);arm.control_joints_at=10.1;clock.monotonic.return_value=10.1
tick();assert arm.planning_sync_pending
clock.monotonic.return_value=10.21;arm.control_joints_at=10.21;tick()
assert not arm.planning_sync_pending and not arm.planning_sync_error
# Unexpected real motion cannot complete synchronization.
a._fast_sync=dict(state,started=10.21,sent=None,stable=None);arm._healthy.return_value={'joint1':1.01};tick()
assert arm.planning_sync_error and a._sync_pub.publish.call_count==1
# Cancellation before publishing also fails closed.
a._fast_sync=dict(state,guard=Mock(side_effect=ValueError('cancelled')),sent=None);tick()
assert arm.planning_sync_error=='cancelled' and a._sync_pub.publish.call_count==1
print('Fast sync: feedback convergence, physical drift and cancellation passed.')

# A late output-gate acknowledgment must never execute a cancelled trajectory.
saved=Path(__file__).with_name('saved_pose.py')
if not saved.exists():saved=Path(__file__).resolve().parents[2]/'agx_arm_bridge/agx_arm_bridge/saved_pose.py'
tree=ast.parse(saved.read_text(encoding='utf-8'))
cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='SavedPoseControl')
method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_saved_pose_gate_ready')
exec(compile(ast.Module(body=[method],type_ignores=[]),'<gate-test>','exec'),ns)
a=types.SimpleNamespace(operation_generation=3,saved_pose_active=True,busy='enabling',gate_service=Mock(),_stop=Mock(),saved_pose_operation={},_check_execution_start=Mock(),execute_plan=Mock())
f=ns['_saved_pose_gate_ready'];ack=types.SimpleNamespace(result=lambda:types.SimpleNamespace(success=True))
f(a,ack,2,10);a.execute_plan.assert_not_called();assert a.gate_service.call_async.call_args.args[0]['data'] is False
a.operation_generation=2;a.busy='enabling';f(a,ack,2,10);a.execute_plan.assert_called_once_with({'seq':10})
print('Output gate: cancelled acknowledgment rejected; valid plan proceeds.')
