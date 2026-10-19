from pathlib import Path
import hashlib,json
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');p=root/'continuous_jog.py';s=p.read_text();h=hashlib.sha256(p.read_bytes()).hexdigest()
s=s.replace('from .rpy_control import rpy_angular_velocity','from .rpy_control import rpy_angular_velocity\nfrom .continuous_speed import directional_scale, ramp_speed',1)
s=s.replace('        self.stop_verifying = False','        self._servo_velocity_hint = {}\n        self._applied_linear = self._applied_angular = 0.\n        self._stream_tick_at = 0.\n        self.stop_verifying = False',1)
a='    def _servo_output(self, msg):\n        if self.continuous_active and msg.points:'
b='''    def _servo_output(self, msg):
        if self.continuous_active and msg.points:
            self._servo_velocity_hint = dict(zip(msg.joint_names,msg.points[0].velocities))'''
assert a in s;s=s.replace(a,b,1)
a='        self.stream_linear,self.stream_angular = linear,angular'
b='''        self.stream_linear,self.stream_angular = linear,angular
        self._servo_velocity_hint = {}
        self._applied_linear = self._applied_angular = 0.
        self._stream_tick_at = time.monotonic()'''
assert a in s;s=s.replace(a,b,1)
start=s.index('        # Stop outward approach before the physical feedback crosses a limit.')
end=s.index('        self.lease_pub.publish(Bool(data=True))',start)
s=s[:start]+'''        from .arm_bridge import JOINT_LIMITS
        actual = dict(zip(self.joints.name, self.joints.position))
        try:
            scale = directional_scale(actual,self._servo_velocity_hint,JOINT_LIMITS)
        except ValueError as exc:
            self._stop(str(exc));return
        if scale<=0.:
            self._stop('沿当前方向已到关节保护边界，停止并等待限位恢复');return
        dt=max(0.,now-self._stream_tick_at)
        self._stream_tick_at=now
        self._applied_linear=ramp_speed(self._applied_linear,self.stream_linear,.1,dt)
        self._applied_angular=ramp_speed(self._applied_angular,self.stream_angular,math.radians(30.),dt)
        linear=self._applied_linear*scale
        angular_speed=self._applied_angular*scale
        self.continuous_report.update(limit_speed_scale=round(scale,4),applied_linear_mm_s=round(linear*1000,3),applied_angular_deg_s=round(math.degrees(angular_speed),3))
''' +s[end:]
s=s.replace('msg.velocities = [self.hold_direction*self.stream_angular]','msg.velocities = [self.hold_direction*angular_speed]',1)
s=s.replace('self.hold_direction*self.stream_linear)','self.hold_direction*linear)',1)
s=s.replace('self.hold_direction*self.stream_angular)','self.hold_direction*angular_speed)',1)
compile(s,str(p),'exec');Path('/tmp/continuous_refined.py').write_text(s);Path('/tmp/continuous_refined.sha').write_text(h)
print('Existing Servo method retained; direction-aware slowdown and speed ramp added')
