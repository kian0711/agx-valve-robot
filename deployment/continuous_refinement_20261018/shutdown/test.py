import ast,types
from pathlib import Path
NS=types.SimpleNamespace
tree=ast.parse(Path('/tmp/web_shutdown_candidate.py').read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
for failure,active,expected in [(False,False,False),(True,False,False),(True,True,True)]:
 calls=[];state={'ok':True}
 class Executor:
  def add_node(self,n):pass
  def spin_once(self,**kw):
   state['ok']=active
   if failure:raise RuntimeError('test failure')
  def shutdown(self):calls.append('executor shutdown')
 arm=NS(hold_active=False,gripper_busy=False,busy=None,workflow_owner=None,process=lambda:calls.append('arm process'),destroy_node=lambda:calls.append('arm destroy'))
 node=NS(arm=arm,workflow=NS(cancel=NS(set=lambda:calls.append('cancel')),tick=lambda:calls.append('workflow tick')),process_arm_launches=lambda:calls.append('launch'),sync_after_home=lambda:calls.append('sync'),close=lambda:calls.append('close'),destroy_node=lambda:calls.append('node destroy'))
 ros=NS(init=lambda **kw:None,ok=lambda:state['ok'],shutdown=lambda:state.update(ok=False))
 scope={'rclpy':ros,'ValveWebNode':lambda:node,'SingleThreadedExecutor':Executor,'ExternalShutdownException':type('Shutdown',(Exception,),{})}
 exec(compile(ast.Module(body=[fn],type_ignores=[]),'main','exec'),scope)
 try:scope['main']()
 except RuntimeError:assert expected
 else:assert not expected
 assert not any(c in calls for c in ['arm process','workflow tick','sync','launch'])
 assert node._closing and 'close' in calls
print('PASS: context shutdown stops all processing; normal runtime exceptions remain visible; resources close')
handler=next(n for n in ast.walk(tree) if isinstance(n,ast.ClassDef) and n.name=='Handler')
method=next(n for n in handler.body if isinstance(n,ast.FunctionDef) and n.name=='handle_one_request')
cls=ast.ClassDef(name='Handler',bases=[ast.Name(id='Base',ctx=ast.Load())],keywords=[],body=[method],decorator_list=[])
for closing,context,exc,raises in [(True,True,RuntimeError,False),(False,False,RuntimeError,False),(False,True,BrokenPipeError,False),(False,True,RuntimeError,True)]:
 class Base:
  def handle_one_request(self):raise exc('test')
 scope={'Base':Base,'node':NS(_closing=closing),'rclpy':NS(ok=lambda:context)}
 exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),'http','exec'),scope)
 obj=scope['Handler']()
 try:obj.handle_one_request()
 except RuntimeError:assert raises
 else:assert not raises;assert obj.close_connection
print('PASS: disconnected clients and shutdown requests close quietly; live request failures are not hidden')
