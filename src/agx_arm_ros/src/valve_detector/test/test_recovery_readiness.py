from source_layout import source_file, implementation_sources
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import pytest

@pytest.mark.parametrize('phase,reason,mode,enabled,expected',[
 ('idle','',1,True,True),('failed','',1,True,True),
 ('planning','',1,True,False),('executing','',1,True,False),
 ('failed','关节起点超限',1,True,False),('idle','',2,True,False),('idle','',1,False,False),('idle','MoveIt 未对齐',1,True,False)])
def test_actual_readiness_is_not_locked_by_a_historical_failure(phase,reason,mode,enabled,expected):
 source=source_file('arm_state')
 tree=ast.parse(source.read_text(encoding='utf-8-sig'))
 method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='snapshot')
 result=next(n.value for n in method.body if isinstance(n,ast.Return))
 expr=next(v for k,v in zip(result.keys,result.values) if isinstance(k,ast.Constant) and k.value=='execution_ready')
 arm=NS(limit_recovery={'phase':phase},enabled_result=enabled,_arm_jog_alignment=lambda:(True,''),execute_action=NS(server_is_ready=lambda:True))
 value=eval(compile(ast.Expression(expr),'actual-readiness','eval'),{'self':arm,'cartesian_reason':reason,'planning_reason':reason,'reason':reason,'mode_fresh':True,'mode':mode})
 assert value is expected
