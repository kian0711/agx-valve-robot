from pathlib import Path
import shutil,time,urllib.request,json,subprocess
p=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/web_arm.py');s=p.read_text()
a="        mode = self.status.ctrl_mode if mode_fresh else None\n        return {'telemetry': display"
b="""        mode = self.status.ctrl_mode if mode_fresh else None
        cartesian_reason = reason
        if not cartesian_reason:
            actual = dict(zip(self.joints.name, self.joints.position)) if self.joints else {}
            outside = []
            for name, (lo, hi) in arm_bridge.JOINT_LIMITS.items():
                q = actual.get(name)
                if q is None or not math.isfinite(q):
                    outside.append(name+' 反馈无效')
                elif not lo <= q <= hi:
                    outside.append(f'{name}={math.degrees(q):.3f}°（范围 {math.degrees(lo):.3f}°～{math.degrees(hi):.3f}°）')
            if outside:
                cartesian_reason = '末端控制起点超限：'+'；'.join(outside)+'。需先恢复到有效姿态'
        return {'telemetry': display"""
assert a in s;s=s.replace(a,b,1)
s=s.replace("'model_error': self.model_error, 'jog_ready': not reason, 'jog_reason': reason", "'model_error': self.model_error, 'jog_ready': not cartesian_reason, 'jog_reason': cartesian_reason")
compile(s,str(p),'exec')
# Regress the exact readiness calculation against in-range, out-of-range and existing-error states.
import ast,math,types
node=next(n for n in ast.walk(ast.parse(s)) if isinstance(n,ast.FunctionDef) and n.name=='snapshot')
start=next(i for i,n in enumerate(node.body) if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='cartesian_reason')
block=compile(ast.Module(body=node.body[start:start+2],type_ignores=[]),'readiness','exec')
for q,reason,blocked in [(0.,'',False),(-1.74145,'',True),(0.,'停止未确认',True)]:
 scope={'reason':reason,'self':types.SimpleNamespace(joints=types.SimpleNamespace(name=['joint2'],position=[q])),'math':math,'arm_bridge':types.SimpleNamespace(JOINT_LIMITS={'joint2':(-1.74,1.74)})};exec(block,scope);assert bool(scope['cartesian_reason'])==blocked
print('PASS: readiness reflects out-of-range feedback and preserves existing blockers')
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=5));assert not any(a['telemetry'].get(k) for k in ('busy','holding','controller_active'))
for dst in [p,Path('/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector/web_arm.py')]:
 shutil.copy2(dst,str(dst)+'.before_limit_readiness_'+time.strftime('%Y%m%d_%H%M%S'));dst.write_text(s)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Readiness display corrected; no movement issued')
