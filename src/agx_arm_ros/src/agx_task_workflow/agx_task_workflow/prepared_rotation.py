"""Explicit two-stage operator action; never an implicit Cartesian fallback."""
import math
import time

PREPARED_ROTATIONS = {
    'prepare_base_x90': '调整到水平把手姿态，再绕 X 轴 +90°',
    'prepare_base_x_minus90': '调整到水平把手姿态，再绕 X 轴 −90°',
}
ROTATION_ACTIONS = {'prepare_base_x90': 'relative_base_x90',
                    'prepare_base_x_minus90': 'relative_base_x_minus90'}


class PreparedRotation:
    pid = unit = None

    def __init__(self, arm, action, recovery, guard, *, return_factory=None, rotation_factory=None):
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        from agx_arm_bridge.saved_pose import select_pose
        from agx_arm_bridge.relative_shortcuts import ResidentShortcut
        from agx_task_workflow.dog_ops_bridge import ResidentReturn
        if action not in PREPARED_ROTATIONS:
            raise ValueError('未知的准备后旋转动作')
        self.arm, self.recovery, self.guard = arm, recovery, guard
        self.rotation_factory = rotation_factory or ResidentShortcut
        self.action = ROTATION_ACTIONS[action]
        self.target = select_pose({'pose_id':'handle_horizontal'}, JOINT_LIMITS)[2]
        self.returncode = None
        self.message = ''
        self.verification_deadline = None
        self.stage = 'preparing'
        self.guard()
        recovery.update(stage=self.stage, message='第 1/2 段：以 4°/s 调整到水平把手姿态；末端位置会改变')
        self.process = None
        if not self.prepared(arm.snapshot()):
            self.process = (return_factory or ResidentReturn)(arm, 'handle_horizontal', 4., recovery)

    def prepared(self, snapshot):
        t = snapshot.get('telemetry') or {}
        q = t.get('joints') or {}
        velocity = t.get('velocity')
        return bool(t.get('fresh') and not t.get('error') and not snapshot.get('fault_code')
                    and snapshot.get('execution_ready')
                    and not any(t.get(k) for k in ('busy','holding','controller_active','stop_pending'))
                    and isinstance(velocity, list) and len(velocity) in (7, 8)
                    and all(type(v) in (int, float) and math.isfinite(v) and abs(v)<.01 for v in velocity)
                    and all(type(q.get(n)) in (int,float) and math.isfinite(q[n])
                            and abs(q[n]-v)<=math.radians(.15) for n,v in self.target.items()))

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        try:
            result = self.process.poll() if self.process is not None else 0
            if result is None:
                return None
            if result:
                state = self.arm.snapshot().get('saved_pose') or {}
                raise ValueError(getattr(self.process,'message','') or state.get('message') or '规划或到位核验失败')
            if self.stage == 'preparing':
                self.guard()  # Stop, expired lease or chassis fault forbids stage two.
                if not self.prepared(self.arm.snapshot()):
                    if self.verification_deadline is None:
                        self.verification_deadline = time.monotonic()+2.
                    if time.monotonic() >= self.verification_deadline:
                        raise ValueError('水平把手姿态未通过真实关节停稳核验，未开始旋转')
                    return None
                self.guard()
                self.stage = 'rotating'
                self.recovery.update(stage=self.stage, message='第 2/2 段：准备姿态已核验，重新规划并执行原地 X 轴旋转')
                self.process = self.rotation_factory(self.arm, self.action, self.recovery)
                return None
            if not self.process.verified(self.arm.snapshot()):
                raise ValueError('旋转终点未通过真实反馈核验')
            self.returncode = 0
        except Exception as exc:
            self.message = ('准备段失败：' if self.stage == 'preparing' else '旋转段失败：')+str(exc)
            self.send_signal(None)
        return self.returncode

    def verified(self, snapshot):
        return self.stage == 'rotating' and self.returncode == 0 and self.process.verified(snapshot)

    def send_signal(self, sig):
        self.returncode = 1  # Latch before STOP: no retry or later stage transition.
        if self.process is not None:
            self.process.send_signal(sig)

    def terminate(self):
        self.send_signal(None)

    def wait(self, timeout):
        return self.returncode
