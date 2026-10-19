from pathlib import Path
import hashlib,json
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');out=Path('/tmp/limit_wait_fix');out.mkdir(exist_ok=True);manifest={}
def patch(n,edits):
 p=root/n;s=p.read_text();manifest[n]=hashlib.sha256(p.read_bytes()).hexdigest()
 for a,b in edits:assert a in s,(n,a[:60]);s=s.replace(a,b,1)
 compile(s,n,'exec');(out/n).write_text(s)
patch('planning_boot.py',[
 ('        while time.monotonic() < deadline:', '        while rclpy.ok():'),
 ("                    publish_status('waiting', reason)\n                    node.get_logger().warning(reason)","                    publish_status('blocked' if '超出限位' in reason or now>=deadline else 'waiting', reason)\n                    if reason != last_reason:\n                        node.get_logger().warning(reason)"),
 ('''        else:
            publish_status('failed', f'恢复检查超时（15 秒），将重试：{last_reason or "尚未连续停稳"}')
            raise RuntimeError(f'No valid stationary joint state within 15 seconds: {last_reason}')''', '''        else:
            return  # Shutdown; invalid feedback never starts a restart loop.'''),
 ('        rclpy.shutdown()', '        if rclpy.ok():\n            rclpy.shutdown()')])
patch('arm_ui.py',[("  if(s.execution_ready){note('准备完成 · 当前已就绪');return;}","  if(s.jog_reason?.includes('起点超限')||s.limit_recovery?.phase==='failed')throw Error(s.limit_recovery?.phase==='failed'?s.limit_recovery.message:s.jog_reason);\n  if(s.execution_ready){note('准备完成 · 当前已就绪');return;}")])
patch('continuous_jog.py',[("        self.lease_pub.publish(Bool(data=True))",'''        # Stop outward approach before the physical feedback crosses a limit.
        from .arm_bridge import JOINT_LIMITS
        actual = dict(zip(self.joints.name, self.joints.position))
        for name, (lo, hi) in JOINT_LIMITS.items():
            q = actual.get(name)
            origin = self._continuous_origin.get(name)
            if q is None or origin is None:
                self._stop('关节反馈缺失，已停止');return
            delta=q-origin
            if (q>=hi-math.radians(1.) and delta>.0001) or (q<=lo+math.radians(1.) and delta<-.0001):
                self._stop(name+' 正在接近关节限位，已提前停止；等待安全回退');return
        self.lease_pub.publish(Bool(data=True))''')])
(out/'manifest.json').write_text(json.dumps(manifest));print('Candidates compiled; strict joint limits unchanged')
