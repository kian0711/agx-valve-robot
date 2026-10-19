import ast,types
from pathlib import Path

def load(path):
 tree=ast.parse(Path(path).read_text())
 cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and any(isinstance(m,ast.FunctionDef) and m.name=='pump' for m in n.body))
 pump=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='pump')
 block=next(n for n in pump.body if isinstance(n,ast.If) and ast.unparse(n.test)=='self.hold_active')
 def deviation(*args):
  if args[0] is None:raise TypeError('missing origin')
  return 'deviation'
 return compile(ast.Module(body=[block],type_ignores=[]),'<actual pump guard>','exec'),deviation

def run(path,starting=False,active=False,origin=None,age=0):
 code,fn=load(path);stops=[]
 pose=types.SimpleNamespace(position=types.SimpleNamespace(x=0,y=0,z=0),orientation=types.SimpleNamespace(x=0,y=0,z=0,w=1))
 obj=types.SimpleNamespace(hold_active=True,hold_heartbeat_at=10-age,tcp_at=10,joints_at=10,status_at=10,hold_joint_name=None,continuous_active=active,continuous_starting=starting,tcp=types.SimpleNamespace(pose=pose),hold_origin_p=origin,hold_origin_q=origin,hold_axis=0,hold_direction=1,_stop=stops.append)
 exec(code,{'self':obj,'now':10,'cartesian_jog_deviation':fn});return stops
original='/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/arm_bridge.py'
fixed='/tmp/arm_bridge_jog_fixed.py'
try:run(original,starting=True)
except TypeError:print('Reproduced original startup crash')
else:raise AssertionError('Original reproduction failed')
assert run(fixed,starting=True)==[]
assert run(fixed,active=True)==[]
assert '起始位姿缺失' in run(fixed)[0]
assert 'deviation' in run(fixed,origin=[0,0,0])[0]
assert '心跳' in run(fixed,starting=True,age=2)[0]
print('PASS: Servo starting/active bypass legacy check; missing legacy origin stops; deviation and heartbeat protections retained')
