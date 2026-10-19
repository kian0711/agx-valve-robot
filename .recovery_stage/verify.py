from pathlib import Path
import ast,types,subprocess,shutil,time,json,urllib.request,sys,re
base=Path('/tmp/agx_recovery_patch/.recovery_stage')
src=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector')
dst=Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector')
for name in ('arm_ui.py','web_camera_valve.py'):compile((base/name).read_text(),name,'exec')
tree=ast.parse((base/'web_camera_valve.py').read_text())
f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='unit_action')
class Fake:
 def run(self,args,**kwargs):assert '--no-block' in args;return types.SimpleNamespace(returncode=0)
ns={'subprocess':Fake(),'MANAGED_UNITS':{'moveit':'agx-arm-planning.service'}}
exec(compile(ast.Module(body=[f],type_ignores=[]),'test','exec'),ns)
assert ns['unit_action']('restart','moveit').returncode==0
sys.path.insert(0,str(src.parent))
ns={'__name__':'valve_detector._recovery_candidate','__package__':'valve_detector'}
exec(compile((base/'arm_ui.py').read_text(),'candidate','exec'),ns)
s=ns['ARM_HTML']
for i,script in enumerate(re.findall(r'<script[^>]*>(.*?)</script>',s,re.S)):Path('/tmp/recovery_script_'+str(i)+'.js').write_text(script)
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=10));t=a.get('telemetry',{})
assert not t.get('busy') and not t.get('holding') and not t.get('controller_active') and not a.get('saved_pose',{}).get('active'),'Arm busy'
print('PASS: Python compile, nonblocking service contract, full HTML render, arm idle')
