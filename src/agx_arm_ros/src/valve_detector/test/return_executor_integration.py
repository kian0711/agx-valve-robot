"""Isolated ROS executor integration: simulated driver only; never use production domain."""
import ast,os,queue,threading,time,types,subprocess,json,sys
from pathlib import Path
from unittest.mock import Mock
assert os.environ.get('ROS_DOMAIN_ID')=='177', 'Must run in isolated domain 177'
import rclpy
from rclpy.node import Node
from rclpy.executors import SingleThreadedExecutor
from sensor_msgs.msg import JointState
from std_srvs.srv import SetBool
from trajectory_msgs.msg import JointTrajectory
root=Path(__file__).resolve().parents[2]
web=root/'agx_studio_web/agx_studio_web/web_camera_valve.py'
bridge=root/'agx_task_workflow/agx_task_workflow/dog_ops_bridge.py'
def extract(source,classname,names,globals_):
 tree=ast.parse(source);cls=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name==classname)
 ns=dict(globals_);exec(compile(ast.Module(body=[x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name in names],type_ignores=[]),'<actual-source>','exec'),ns)
 return {n:ns[n] for n in names}
names=['process_arm_launches','request_planning_sync','_begin_fast_sync','_finish_fast_sync','_tick_fast_sync']
methods=extract(web.read_text(),'ValveWebNode',names,dict(time=time,managed_systemd=lambda:True,_exception_logger=Mock(),unit_action=Mock(side_effect=AssertionError('unexpected service restart'))))
Controller=type('Controller',(Node,),methods)
rclpy.init();node=Controller('isolated_web');sim=Node('isolated_driver');executor=SingleThreadedExecutor();executor.add_node(node);executor.add_node(sim)
real={f'joint{i}':0.1 for i in range(1,8)};virtual={n:v+.1 for n,v in real.items()};ages=[]
class Arm:
 def __init__(self):
  self.recovery_active=True;self.stop_verifying=False;self.hold_active=False;self.busy=None
  self.arm_action_active=False;self.gripper_action_active=False;self.servo_driver_active=False
  self.effector_type='none';self.control_joints=None;self.control_joints_at=0;self.actual_at=0
  self.planning_sync_pending=False;self.planning_sync_error=None;self.reseed_required=False
  self.receive=Mock();self.cartesian_service=Mock();self.gate_service=node.create_client(SetBool,'control_enable')
 def _healthy(self):
  age=time.monotonic()-self.actual_at;ages.append(age)
  if age>.8:raise ValueError('机械臂反馈超时，不能规划或执行')
  return dict(real)
 def ready_for_reseed(self):
  try:self._healthy();return True
  except ValueError:return False
 def snapshot(self):
  aligned=self.control_joints is not None and max(abs(a-b) for a,b in zip(self.control_joints.position,real.values()))<.002
  return {'telemetry':{'fresh':time.monotonic()-self.actual_at<.8,'error':0,'arm_jog_ready':aligned,'moveit':True},'execution_ready':aligned and not self.planning_sync_pending,'planning_reason':'' if aligned else 'misaligned'}
arm=Arm();node.arm=arm;node._sync_pending=False;node._arm_commands=queue.Queue()
def gate(req,res):
 assert not req.data,'Integration must never open output'
 res.success=True;return res
sim.create_service(SetBool,'control_enable',gate)
pub=sim.create_publisher(JointState,'feedback/joint_states',10);cpub=sim.create_publisher(JointState,'control/joint_states',10)
def real_cb(msg):arm.actual_at=time.monotonic()
def control_cb(msg):arm.control_joints=msg;arm.control_joints_at=time.monotonic()
node.create_subscription(JointState,'feedback/joint_states',real_cb,10);node.create_subscription(JointState,'control/joint_states',control_cb,10)
def trajectory(msg):virtual.update(dict(zip(msg.joint_names,msg.points[-1].positions)))
sim.create_subscription(JointTrajectory,'/arm_controller/joint_trajectory',trajectory,10)
def publish():
 a=JointState();a.name=list(real);a.position=list(real.values());pub.publish(a)
 b=JointState();b.name=list(virtual);b.position=list(virtual.values());cpub.publish(b)
sim.create_timer(.01,publish)
def pump(seconds):
 end=time.monotonic()+seconds
 while time.monotonic()<end:executor.spin_once(timeout_sec=.005);node.process_arm_launches()
pump(1.5)
assert arm.gate_service.service_is_ready() and arm.actual_at

def run(source):
 funcs=extract(source,'DogOpsBridge',['_return_after_stop'],dict(time=time))
 b=types.SimpleNamespace(node=node,recovery={'active':True,'client':'test','seq':1,'message':'','timings_ms':{}},_recovery_cancel=threading.Event(),_check_recovery_session=lambda:None,_recover_arm_planned=Mock(),arm_status=arm.snapshot)
 def chassis(**kw):time.sleep(.3);return {'connected':True,'estop':{'available':True,'active':False},'nav_serial':{'active':False}}
 b.chassis_state=chassis
 node._fast_sync=None;node._sync_pending=False;node._arm_commands=queue.Queue();arm.planning_sync_pending=False;arm.planning_sync_error=None;arm.recovery_active=True
 virtual.update({n:v+.1 for n,v in real.items()});pump(.15)
 thread=threading.Thread(target=funcs['_return_after_stop'],args=(b,));started=time.monotonic();thread.start()
 deadline=started+6
 while thread.is_alive() and time.monotonic()<deadline:pump(.005)
 if thread.is_alive():b._recovery_cancel.set();thread.join(1)
 return {'handoff':b._recover_arm_planned.called,'elapsed_ms':round((time.monotonic()-started)*1000),'message':b.recovery.get('message')}
try:
 old=subprocess.check_output(['git','show','549c638:src/agx_arm_ros/src/agx_task_workflow/agx_task_workflow/dog_ops_bridge.py'],text=True)
 baseline=run(old);print('BASELINE',json.dumps(baseline,ensure_ascii=False),flush=True)
 assert not baseline['handoff'],'Expected previous blocking chain to fail'
 results=[run(bridge.read_text()) for _ in range(10)]
 print('FIXED',json.dumps(results,ensure_ascii=False),flush=True)
 assert all(r['handoff'] for r in results),results
 assert all(r['elapsed_ms']<2000 for r in results),results
 print('PASS: actual ROS callbacks, simulated gate ACK, controller topic, fresh feedback, 300ms chassis latency; 10 consecutive handoffs under 2s. No real hardware execution.',flush=True)
finally:
 executor.shutdown();node.destroy_node();sim.destroy_node();rclpy.shutdown()

