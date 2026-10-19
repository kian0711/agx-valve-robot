from pathlib import Path
import ast,types,math
p=Path('/tmp/hold_health_fix/arm_bridge.py');tree=ast.parse(p.read_text());fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_healthy')
NS=types.SimpleNamespace;limits={'joint4':(-1.01,2.14)};scope={'math':math,'time':NS(monotonic=lambda:100.),'JOINT_LIMITS':limits}
exec(compile(ast.Module(body=[fn],type_ignores=[]),'actual health','exec'),scope)
for status,error,comm,angle,ok in [(0,0,[],1.,True),(1,0,[],1.,False),(6,0,[],1.,False),(0,1,[],1.,False),(0,0,[True],1.,False),(0,0,[],2.15,False)]:
 obj=NS(tcp_at=100.,joints_at=100.,status_at=100.,status=NS(arm_status=status,err_status=error,communication_status_joint=comm),joints=NS(name=['joint4'],position=[angle],velocity=[0.]))
 try:scope['_healthy'](obj)
 except ValueError as e:
  assert not ok
  if status==1:assert '急停' in str(e)
 else:assert ok
print('PASS: emergency stop with error code zero is rejected; normal state allowed; brakes/fault/communication/limit guards retained')
