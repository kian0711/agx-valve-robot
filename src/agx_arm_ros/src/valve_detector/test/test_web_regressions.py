from source_layout import source_file, implementation_sources, function_source
import ast,types,subprocess,logging
from pathlib import Path
import pytest
BASE=Path(__file__).parents[1]/'valve_detector'
def function(file,name):
 path,actual_name=function_source(file,name)
 tree=ast.parse(path.read_text())
 return next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==actual_name)

def test_service_timeout_is_reported_not_a_process_crash():
 fn=function('web_camera_valve.py','unit_action')
 class Runner:
  TimeoutExpired=subprocess.TimeoutExpired
  CompletedProcess=subprocess.CompletedProcess
  def run(self,command,**kwargs):
   assert '--no-block' in command
   raise subprocess.TimeoutExpired(command,kwargs['timeout'])
 scope={'subprocess':Runner(),'MANAGED_UNITS':{'moveit':'planning'}}
 exec(compile(ast.Module(body=[fn],type_ignores=[]),'service','exec'),scope)
 result=scope['unit_action']('restart','moveit')
 assert result.returncode==1 and '服务请求失败' in result.stderr

@pytest.mark.parametrize('starting,active,origin,age,expected',[(True,False,None,0,None),(False,True,None,0,None),(False,False,None,0,'起始位姿缺失'),(False,False,[0,0,0],0,'deviation'),(True,False,None,2,'心跳')])
def test_jog_lifecycle(starting,active,origin,age,expected):
 pump=function('arm_bridge.py','pump')
 block=next(n for n in pump.body if isinstance(n,ast.If) and ast.unparse(n.test)=='self.hold_active')
 stops=[];NS=types.SimpleNamespace
 pose=NS(position=NS(x=0,y=0,z=0),orientation=NS(x=0,y=0,z=0,w=1))
 arm=NS(hold_active=True,hold_heartbeat_at=10-age,tcp_at=10,joints_at=10,status_at=10,hold_joint_name=None,continuous_active=active,continuous_starting=starting,tcp=NS(pose=pose),hold_origin_p=origin,hold_origin_q=origin,hold_axis=0,hold_direction=1,_stop=stops.append)
 def deviation(origin,*args):assert origin is not None;return 'deviation'
 exec(compile(ast.Module(body=[block],type_ignores=[]),'jog','exec'),{'self':arm,'now':10,'cartesian_jog_deviation':deviation})
 if expected:assert expected in stops[0]
 else:assert not stops

def test_misaligned_moveit_does_not_block_direct_servo():
 method=function('web_arm.py','snapshot')
 block=next(n for n in method.body if isinstance(n,ast.Try))
 scope={'self':types.SimpleNamespace(stop_verifying=False,teach_active=False,teach_pending=False,_healthy=lambda:None,reseed_required=False,continuous_ready=lambda:True),'reason':''}
 scope.update(_safety_logger=logging.getLogger('valve_detector.safety.test'),_exception_logger=logging.getLogger(__name__))
 exec(compile(ast.Module(body=[block],type_ignores=[]),'snapshot','exec'),scope)
 assert scope['reason']==''
 assert '_arm_jog_alignment' not in ast.unparse(block)
 assert 'alignment_reason if not aligned' in ast.unparse(method)
