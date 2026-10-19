from pathlib import Path
p=Path('/tmp/hold_health_fix/arm_bridge.py');s=p.read_text()
a='''        if msg.err_status != 0 and (self.hold_active or self.busy in ("executing", "verifying")):
            emit({"type": "error", "message": f"机械臂故障码 {msg.err_status}，已请求停止"})
            self._stop()'''
b='''        abnormal = msg.arm_status != 0 or msg.err_status != 0 or any(msg.communication_status_joint)
        if abnormal and (self.hold_active or self.busy in ("executing", "verifying")):
            reason=f"机械臂驱动状态 {msg.arm_status}、故障码 {msg.err_status}，已请求停止"
            emit({"type": "error", "message": reason})
            self._stop(reason)'''
assert a in s;s=s.replace(a,b,1);compile(s,str(p),'exec');p.write_text(s)
