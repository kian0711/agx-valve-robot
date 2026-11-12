from source_layout import source_file, implementation_sources
import ast,math,time,types
from pathlib import Path
import pytest
P=source_file('arm_bridge')
NS=types.SimpleNamespace
@pytest.mark.parametrize('status,error,communication,expected',[(0,0,[],True),(1,0,[],False),(6,0,[],False),(0,1,[],False),(0,0,[True],False)])
def test_real_health_checks_drive_status(status,error,communication,expected):
 fn=next(n for n in ast.walk(ast.parse(P.read_text())) if isinstance(n,ast.FunctionDef) and n.name=='_healthy')
 scope={'math':math,'time':NS(monotonic=lambda:100.),'JOINT_LIMITS':{'joint4':(-1.01,2.14)}}
 exec(compile(ast.Module(body=[fn],type_ignores=[]),'health','exec'),scope)
 arm=NS(tcp_at=100.,joints_at=100.,status_at=100.,status=NS(arm_status=status,err_status=error,communication_status_joint=communication),joints=NS(name=['joint4'],position=[1.],velocity=[0.]))
 if expected:assert scope['_healthy'](arm)=={'joint4':1.}
 else:
  with pytest.raises(ValueError):scope['_healthy'](arm)
@pytest.mark.parametrize('status,error,comm,holding,stop',[(1,0,[],True,True),(0,0,[True],True,True),(0,1,[],True,True),(0,0,[],True,False),(1,0,[],False,False)])
def test_fault_callback_cancels_active_hold(status,error,comm,holding,stop):
 fn=next(n for n in ast.walk(ast.parse(P.read_text())) if isinstance(n,ast.FunctionDef) and n.name=='_on_status')
 stopped=[];events=[];scope={'time':NS(monotonic=lambda:100.),'emit':events.append}
 exec(compile(ast.Module(body=[fn],type_ignores=[]),'status','exec'),scope)
 arm=NS(emit=events.append,hold_active=holding,busy=None,_stop=lambda *a:stopped.append(a))
 scope['_on_status'](arm,NS(arm_status=status,err_status=error,communication_status_joint=comm))
 assert bool(stopped)==stop
