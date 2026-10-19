import ast,math,types
from pathlib import Path
from unittest.mock import Mock,patch
import importlib.util
spec=importlib.util.spec_from_file_location('valve_detector.wait_candidate','/tmp/limit_wait_fix/planning_boot.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
# Exercise the real main loop for over the old 15-second timeout, with an out-of-bounds joint.
node=types.SimpleNamespace(joint_at=100.,status_at=100.,joints=types.SimpleNamespace(name=['joint2','gripper'],position=[-1.75,0.],velocity=[0.,0.]),status=types.SimpleNamespace(err_status=0,arm_status=0,motion_status=0,communication_status_joint=[]),destroy_node=Mock(),get_logger=lambda:types.SimpleNamespace(warning=Mock()))
j=types.SimpleNamespace(attrib={'name':'joint2','type':'revolute'},find=lambda _:types.SimpleNamespace(attrib={'lower':'-1.74','upper':'1.74'}))
clock=iter([0.,0.,20.,40.]);ok=iter([True,True,False,False]);reports=[]
with patch.object(m,'Seed',return_value=node),patch.object(m.rclpy,'init'),patch.object(m.rclpy,'spin_once'),patch.object(m.rclpy,'ok',side_effect=lambda:next(ok)),patch.object(m,'get_package_share_directory',return_value='/tmp'),patch.object(m.ET,'parse',return_value=types.SimpleNamespace(findall=lambda _:[j])),patch.object(m.time,'monotonic',side_effect=lambda:next(clock)),patch.object(m,'publish_status',side_effect=lambda *a:reports.append(a)),patch.object(m.os,'execvp') as launch:
 m.main();launch.assert_not_called()
assert any(a[0]=='blocked' for a in reports),reports
print('PASS: limit block survives old 15-second timeout without restart/launch; shutdown exits')
# Exact new pre-limit branch, no publishers or robot used.
tree=ast.parse(Path('/tmp/limit_wait_fix/continuous_jog.py').read_text());tick=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_continuous_tick');loop=next(n for n in tick.body if isinstance(n,ast.For))
fn=ast.FunctionDef(name='guard',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg='self')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=[loop],decorator_list=[]);ns={'math':math,'JOINT_LIMITS':{'joint2':(-1.74,1.74)}}
exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'guard','exec'),ns)
for q,origin,stop in [(1.73,1.72,True),(1.72,1.73,False),(-1.73,-1.72,True),(-1.72,-1.73,False),(.1,0.,False)]:
 calls=[];ns['actual']={'joint2':q};a=types.SimpleNamespace(_continuous_origin={'joint2':origin},_stop=calls.append);ns['guard'](a);assert bool(calls)==stop
print('PASS: outward approach stops early; inward and central motion unaffected')
