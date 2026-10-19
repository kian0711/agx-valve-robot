import os,signal,subprocess,time,json,math,urllib.request,xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
import rclpy
from rclpy.node import Node
from geometry_msgs.msg import TwistStamped
from trajectory_msgs.msg import JointTrajectory
from sensor_msgs.msg import JointState
from std_srvs.srv import Trigger
root=ET.parse('/home/dog/agx_arm_ws/install/agx_arm_description/share/agx_arm_description/agx_arm_urdf/nero/urdf/nero_description.urdf')
def R(axis,a):
 x,y,z=axis;c=math.cos(a);t=1-c;s=math.sin(a);return np.array([[t*x*x+c,t*x*y-s*z,t*x*z+s*y],[t*x*y+s*z,t*y*y+c,t*y*z-s*x],[t*x*z-s*y,t*y*z+s*x,t*z*z+c]])
def fk(q):
 frames={'world':np.eye(4),'base_link':np.eye(4)}
 pending=list(root.findall('joint'))
 while pending:
  ready=[j for j in pending if j.find('parent').get('link') in frames]
  if not ready:break
  for j in ready:
   o=j.find('origin');xyz=list(map(float,o.get('xyz','0 0 0').split())) if o is not None else [0]*3;rpy=list(map(float,o.get('rpy','0 0 0').split())) if o is not None else [0]*3
   t=np.eye(4);t[:3,3]=xyz;t[:3,:3]=R([0,0,1],rpy[2])@R([0,1,0],rpy[1])@R([1,0,0],rpy[0]);m=np.eye(4)
   if j.get('type')=='revolute':m[:3,:3]=R(list(map(float,j.find('axis').get('xyz').split())),q[j.get('name')])
   frames[j.find('child').get('link')]=frames[j.find('parent').get('link')]@t@m;pending.remove(j)
 return frames['link7'][:3,3]
status=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4))
assert not status['telemetry']['holding'] and not status['telemetry']['busy'] and not status.get('servo_driver_active'), 'Live arm control active: skip probe'
import resource
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
subprocess.run(['systemctl','--user','stop','agx-arm-servo.service'],check=True)
log=open('/tmp/isolated_servo_probe.log','w')
process=subprocess.Popen(['ros2','launch','valve_detector','continuous_servo.launch.py','servo_name:=codex_axis_probe','output_topic:=/codex_axis_probe/trajectory'],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
Path('/tmp/codex_axis_probe.pid').write_text(str(process.pid))
rclpy.init();node=Node('codex_isolated_axis_probe');samples=[];actual={};initial=status['telemetry']['joints'];results=[]
def joints(msg):
 actual.update(zip(msg.name,msg.position))
 if any(abs(actual.get(k,v)-v)>math.radians(.1) for k,v in initial.items() if k.startswith('joint')):raise RuntimeError('Arm moved during isolated calculation probe')
def output(msg):
 if msg.points and all(n in actual for n in msg.joint_names):
  target=dict(actual);target.update(zip(msg.joint_names,msg.points[0].positions));delta=(fk(target)-fk(actual))*1000
  if not np.all(np.isfinite(delta)):
   Path('/tmp/probe_invalid_frame.json').write_text(json.dumps({'names':msg.joint_names,'target':list(msg.points[0].positions),'actual':actual,'velocity':list(msg.points[0].velocities)},indent=2))
   return
  samples.append(delta)
node.create_subscription(JointState,'/feedback/joint_states',joints,10)
node.create_subscription(JointTrajectory,'/codex_axis_probe/trajectory',output,10)
pub=node.create_publisher(TwistStamped,'/codex_axis_probe/delta_twist_cmds',1)
try:
 for service in ['start_servo','pause_servo','unpause_servo']:
  client=node.create_client(Trigger,'/codex_axis_probe/'+service)
  if not client.wait_for_service(timeout_sec=15):raise RuntimeError('Isolated calculation service unavailable: '+service)
  future=client.call_async(Trigger.Request());rclpy.spin_until_future_complete(node,future,timeout_sec=15)
  assert future.done() and future.result().success,(service,str(future.result()) if future.done() else 'isolated startup timeout')
  if service=='pause_servo':
   until=time.monotonic()+.5
   while time.monotonic()<until:
    zero=TwistStamped();zero.header.frame_id='base_link';zero.header.stamp=node.get_clock().now().to_msg();pub.publish(zero);rclpy.spin_once(node,timeout_sec=.02)
 for axis in range(3):
  pair=[]
  for sign in [-1,1]:
   samples.clear();deadline=time.monotonic()+.7
   while time.monotonic()<deadline:
    msg=TwistStamped();msg.header.frame_id='base_link';msg.header.stamp=node.get_clock().now().to_msg();setattr(msg.twist.linear,('x','y','z')[axis],sign*.005);pub.publish(msg);rclpy.spin_once(node,timeout_sec=.02)
   assert len(samples)>=3,('No valid samples',axis,sign)
   mean=np.mean(samples[-5:],axis=0);pair.append(mean)
   results.append({'axis':('X','Y','Z')[axis],'sign':sign,'predicted_delta_mm':np.round(mean,6).tolist(),'samples':len(samples)})
  direction=(pair[1]-pair[0])/2
  expected=float(direction[axis]);cross=float(np.linalg.norm(np.delete(direction,axis)))
  assert expected>0 and cross<max(.01,expected*.2),('Axis consistency failed',axis,direction.tolist())
 print(json.dumps({'passed':True,'hardware_output_topic':'none; isolated /codex_axis_probe/trajectory','results':results},ensure_ascii=False,indent=2),flush=True)
 Path('/tmp/isolated_axis_results.json').write_text(json.dumps(results,indent=2))
finally:
 Path('/tmp/isolated_axis_results_partial.json').write_text(json.dumps(results,indent=2))
 try:
  if process.poll() is None:
   os.killpg(process.pid,signal.SIGINT)
   try:process.wait(timeout=4)
   except subprocess.TimeoutExpired:
    os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=3)
 finally:
  node.destroy_node()
  if rclpy.ok():rclpy.shutdown()
  log.close()
  subprocess.run(['systemctl','--user','start','agx-arm-servo.service'],check=True)
  print('Restored primary Servo service; no driver gate/lease or motor command was sent',flush=True)