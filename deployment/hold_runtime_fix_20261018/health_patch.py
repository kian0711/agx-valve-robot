from pathlib import Path
import hashlib,json
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');out=Path('/tmp/hold_health_fix');out.mkdir(exist_ok=True);manifest={}
def edit(n,changes):
 p=root/n;s=p.read_text();manifest[n]=hashlib.sha256(p.read_bytes()).hexdigest()
 for a,b in changes:assert a in s,(n,a[:60]);s=s.replace(a,b,1)
 compile(s,n,'exec');(out/n).write_text(s)
edit('arm_bridge.py',[("        if self.status.err_status:\n            raise ValueError", "        if self.status.arm_status != 0:\n            label='急停' if self.status.arm_status==1 else '异常'\n            raise ValueError(f'机械臂驱动处于{label}状态（arm_status={self.status.arm_status}），禁止规划和运动')\n        if self.status.err_status:\n            raise ValueError")])
edit('web_arm.py',[
 ("        display = dict(self.telemetry, fresh=fresh)","        display = dict(self.telemetry, fresh=fresh, arm_status=self.status.arm_status if self.status is not None and time.monotonic()-self.status_at<.8 else None)"),
 ("        if fresh and not self.teach_active and not self.teach_pending:","        if fresh and not self.teach_active and not self.teach_pending and self.status is not None and self.status.arm_status==0:")])
edit('arm_ui.py',[
 ("  if(!s.execution_ready&&(s.jog_reason?.includes('起点超限')", "  if(s.telemetry?.arm_status===1)throw Error('机械臂处于急停状态，禁止自动使能；需先排查超限和保持状态');\n  if(!s.execution_ready&&(s.jog_reason?.includes('起点超限')"),
 ("+' ｜故障码：'+(t.error??'--');", "+' ｜驱动状态：'+(t.arm_status===1?'急停':t.arm_status===0?'正常':t.arm_status??'未知')+' ｜故障码：'+(t.error??'--');")])
(out/'manifest.json').write_text(json.dumps(manifest));print('Candidate explicitly blocks emergency-stop state; no emergency reset or enable added')
