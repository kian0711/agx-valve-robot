from pathlib import Path
import shutil,time,subprocess,ast,math
p=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/planning_boot.py');s=p.read_text()
s=s.replace('def validate_positions(names, positions, limits):','def validate_positions(names, positions, limits, recovery_seed=False):',1)
a="        if not lower <= value <= upper:\n            raise ValueError"
b="        if recovery_seed and lower-.002 <= value <= upper+.002:\n            angles[name] = min(upper,max(lower,value))\n        elif not lower <= value <= upper:\n            raise ValueError"
assert a in s;s=s.replace(a,b,1)
s=s.replace('seed = validate_positions(node.joints.name, node.joints.position, limits)','seed = validate_positions(node.joints.name, node.joints.position, limits, recovery_seed=True)',1)
compile(s,str(p),'exec')
f=next(n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name=='validate_positions');ns={'math':math};exec(compile(ast.Module(body=[f],type_ignores=[]),'test','exec'),ns)
for enabled,angle,expected in [(True,-1.7415,-1.74),(True,0,0),(True,-1.75,None),(False,-1.7415,None)]:
 try:r=ns['validate_positions'](['joint2','gripper'],[angle,0],{'joint2':(-1.74,1.74)},recovery_seed=enabled)
 except ValueError:assert expected is None
 else:assert r['joint2']==expected
print('PASS: recovery seed bounded at .002 rad; large excess and strict default rejected')
for dst in [p,Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector/planning_boot.py')]:
 shutil.copy2(dst,str(dst)+'.before_recovery_seed_'+time.strftime('%Y%m%d_%H%M%S'));dst.write_text(s)
subprocess.run(['systemctl','--user','restart','agx-arm-planning.service'],check=True)
