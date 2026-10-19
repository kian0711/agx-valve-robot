import importlib.util,math,types,time
from unittest.mock import patch
from pathlib import Path
spec=importlib.util.spec_from_file_location('continuous_speed','/tmp/continuous_speed.py');speed=importlib.util.module_from_spec(spec);spec.loader.exec_module(speed)
L={'j':(-1.,1.)}
assert speed.directional_scale({'j':.99},{'j':-.1},L)==1.
a=speed.directional_scale({'j':.99},{'j':.1},L);assert 0<a<1
assert speed.directional_scale({'j':.999},{'j':.1},L)==0.
for q in [float('nan'),1.001]:
 try:speed.directional_scale({'j':q},{'j':.1},L)
 except ValueError:pass
 else:raise AssertionError('Invalid position accepted')
assert speed.ramp_speed(0,.02,.1,.02)==.002
assert speed.ramp_speed(.02,.005,.1,.02)==.018000000000000002
print('PASS: outward slows; inward remains available; final boundary blocks; finite inputs and speed ramps checked')
# Import candidate against the real ROS message types, but use fake publishers.
import sys
sys.path.insert(0,'/tmp');sys.modules['valve_detector.continuous_speed']=speed
spec=importlib.util.spec_from_file_location('valve_detector.refined_candidate','/tmp/continuous_refined.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
from valve_detector.arm_bridge import JOINT_LIMITS
NS=types.SimpleNamespace
for axis in range(6):
 stops=[];twists=[];leases=[]
 origin=[0.,0.,.3];q=[0.,0.,0.,1.]
 fake=NS(continuous_starting=False,continuous_active=True,hold_active=True,owner='test',hold_seq=1,sequence_cancelled=lambda *a:False,hold_heartbeat_at=1.,tcp_at=1.,joints_at=1.,status_at=1.,hold_joint_name=None,hold_axis=axis,hold_direction=1,
  tcp=NS(pose=NS(position=NS(x=0.,y=0.,z=.3),orientation=NS(x=0.,y=0.,z=0.,w=1.))),continuous_origin_p=origin,continuous_origin_q=q,continuous_report={},joints=NS(name=list(JOINT_LIMITS),position=[(lo+hi)/2 for lo,hi in JOINT_LIMITS.values()]),_servo_velocity_hint={},_applied_linear=0.,_applied_angular=0.,_stream_tick_at=0.,stream_linear=.02,stream_angular=math.radians(8),lease_pub=NS(publish=leases.append),twist_pub=NS(publish=twists.append),get_clock=lambda:NS(now=lambda:NS(to_msg=lambda:__import__('builtin_interfaces.msg',fromlist=['Time']).Time())),_stop=stops.append)
 for i in range(50):
  now=.02*(i+1);fake.hold_heartbeat_at=fake.tcp_at=fake.joints_at=fake.status_at=now
  with patch.object(mod.time,'monotonic',return_value=now):mod.ContinuousJog._continuous_tick(fake)
 assert len(twists)==50 and not stops,(axis,len(twists),stops)
 vectors=[(m.twist.linear.x,m.twist.linear.y,m.twist.linear.z,m.twist.angular.x,m.twist.angular.y,m.twist.angular.z) for m in twists]
 assert vectors[-1][axis]>0 and all(abs(v)<1e-10 for j,v in enumerate(vectors[-1]) if j!=axis)
 assert all(vectors[i][axis]<=vectors[i+1][axis]+1e-10 for i in range(49))
print('PASS: six axes each sustain 50 ticks with monotonic acceleration, correct axis and no fake stops; no hardware node created')
