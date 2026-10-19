import ast,types,time,json,urllib.request,hashlib,shutil,subprocess
from pathlib import Path
source=Path('/tmp/continuous_axis_guard.py');tree=ast.parse(source.read_text())
method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_continuous_tick')
block=next(n for n in method.body if isinstance(n,ast.If) and ast.unparse(n.test)=='self.hold_joint_name is None')
fn=ast.FunctionDef(name='check',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg='self')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=[block],decorator_list=[])
ns={'__package__':'valve_detector'};exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'guard','exec'),ns)
NS=types.SimpleNamespace
for pos,expected in [([.01,0,0],False),([0,0,.003],True),([-.002,0,0],True)]:
 stops=[];arm=NS(hold_joint_name=None,tcp=NS(pose=NS(position=NS(x=pos[0],y=pos[1],z=pos[2]),orientation=NS(x=0,y=0,z=0,w=1))),continuous_origin_p=[0,0,0],continuous_origin_q=[0,0,0,1],continuous_report={},hold_axis=0,hold_direction=1,_stop=stops.append)
 ns['check'](arm);assert bool(stops)==expected,(pos,stops)
print('PASS: aligned X motion accepted; Z drift and reversed X request stop')
p=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/continuous_jog.py');assert hashlib.sha256(p.read_bytes()).hexdigest()==Path('/tmp/continuous_axis_guard.sha').read_text()
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4));t=a['telemetry'];assert not any(t.get(k) for k in ('busy','holding','controller_active')) and not a.get('saved_pose',{}).get('active'),'Arm busy'
for target in [p,Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector/continuous_jog.py')]:
 shutil.copy2(target,str(target)+'.before_axis_'+time.strftime('%Y%m%d_%H%M%S'));shutil.copy2(source,target)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Deployed direction feedback monitoring; no physical motion sent')
