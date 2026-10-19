from pathlib import Path
import json,hashlib
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');out=Path('/tmp/jog_followup');out.mkdir(exist_ok=True);manifest={}
def edit(n,edits):
 p=root/n;s=p.read_text();manifest[n]=hashlib.sha256(p.read_bytes()).hexdigest()
 for a,b in edits:assert a in s,(n,a[:80]);s=s.replace(a,b,1)
 compile(s,n,'exec');(out/n).write_text(s)
edit('continuous_speed.py',[("def ramp_speed(current, target, acceleration, dt):",'''def position_velocity_hint(names, positions, actual, horizon):
    if not math.isfinite(horizon) or not 0<horizon<=.1:
        raise ValueError('Servo 位置目标时间跨度无效')
    if len(names)!=len(positions) or len(set(names))!=len(names) or not names:
        raise ValueError('Servo 位置目标维数无效')
    result={}
    for name,q in zip(names,positions):
        current=actual.get(name)
        if current is None or not math.isfinite(q) or not math.isfinite(current):
            raise ValueError('Servo 位置目标或实测关节无效')
        result[name]=(q-current)/horizon
    return result


def ramp_speed(current, target, acceleration, dt):''')])
edit('continuous_jog.py',[
 ('from .continuous_speed import directional_scale, ramp_speed','from .continuous_speed import directional_scale, ramp_speed, position_velocity_hint'),
 ('        self._servo_velocity_hint = {}\n        self._applied_linear', '        self._servo_velocity_hint = {}\n        self._servo_resume_at = None\n        self._applied_linear'),
 ('            self._servo_velocity_hint = dict(zip(msg.joint_names,msg.points[0].velocities))', '''            point=msg.points[0]
            horizon=point.time_from_start.sec+point.time_from_start.nanosec/1e9
            actual=dict(zip(self.joints.name,self.joints.position)) if self.joints else {}
            try:
                self._servo_velocity_hint=position_velocity_hint(msg.joint_names,point.positions,actual,horizon)
            except ValueError as exc:
                self._stop(str(exc));return
            self.continuous_report['servo_target_q']=list(point.positions)
            self.continuous_report['servo_reported_velocity']=list(point.velocities)
            self.continuous_report['target_velocity_hint']=dict(self._servo_velocity_hint)'''),
 ('            self.servo_unpause.call_async(Trigger.Request()).add_done_callback(lambda f:self._servo_unpaused(f,generation))', '''            self.servo_pause.call_async(Trigger.Request()).add_done_callback(lambda f:self._servo_paused_for_start(f,generation))'''),
 ('    def _servo_unpaused(self, future, generation):', '''    def _servo_paused_for_start(self,future,generation):
        if not self._still_pressed(generation):return
        try:
            if not future.result().success:raise ValueError('Servo 反馈同步前暂停失败')
            self._zero_velocity()
            # Humble resets smoothing filters from measured joints while paused.
            # Wait five normal 20 ms calculation cycles; never sleep the executor.
            self._servo_resume_at=time.monotonic()+.1
        except Exception as exc:self._stop(str(exc))

    def _servo_unpaused(self, future, generation):'''),
 ("        self.continuous_active = self.continuous_starting = False\n        if continuous:","        self.continuous_active = self.continuous_starting = False\n        self._servo_resume_at=None\n        if continuous:"),
 ("        if not self.continuous_active:\n            return\n        now = time.monotonic()",'''        if self.continuous_starting and self._servo_resume_at is not None and time.monotonic()>=self._servo_resume_at:
            self._servo_resume_at=None
            generation=self.operation_generation
            self.servo_unpause.call_async(Trigger.Request()).add_done_callback(lambda f:self._servo_unpaused(f,generation))
        if not self.continuous_active:
            return
        now = time.monotonic()''')])
(out/'manifest.json').write_text(json.dumps(manifest));print('Candidate adds measured-target slowdown and nonblocking filter synchronization')
