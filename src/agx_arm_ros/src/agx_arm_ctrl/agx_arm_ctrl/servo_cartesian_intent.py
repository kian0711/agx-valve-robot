"""Fresh Cartesian input intent, independent of joint tracking corrections."""
import math


class CartesianCommandIntent:
    """Identify XYZ direction/neutral changes without interpreting IK velocities.

    This is an additional observation of the existing Servo input topic. It
    cannot enable motion, renew a driver lease or relax trajectory validation.
    Other control modes retain the existing joint-vector reversal handling.
    """
    timeout = .15

    def __init__(self):
        self.mode = None
        self.axes = (0., 0., 0.)
        self.signature = (0, 0, 0)
        self.updated_at = None
        self.revision = 0

    def update(self, linear, angular, now):
        if (len(linear) != 3 or len(angular) != 3
                or not all(math.isfinite(v) for v in [*linear, *angular, now])
                or self.updated_at is not None and now <= self.updated_at):
            raise ValueError('末端输入方向或时序无效')
        xyz = not any(angular) and (any(linear) or self.mode == 'xyz')
        signature = tuple(0 if v == 0 else (1 if v > 0 else -1) for v in linear)
        if xyz and (self.mode != 'xyz' or signature != self.signature):
            self.revision += 1
        self.mode = 'xyz' if xyz else None
        self.axes = tuple(linear) if xyz else (0., 0., 0.)
        self.signature = signature if xyz else (0, 0, 0)
        self.updated_at = now

    def is_reversal(self, previous_axes):
        """Compare against intent consumed by a trajectory, not queued inputs."""
        if previous_axes is None:
            return False
        product = math.sqrt(sum(v*v for v in previous_axes)*sum(v*v for v in self.axes))
        return product > 0 and sum(a*b for a,b in zip(previous_axes,self.axes)) < -.5*product

    def snapshot(self, now):
        if self.mode != 'xyz':
            return None
        if not math.isfinite(now) or now < self.updated_at or now-self.updated_at > self.timeout:
            raise ValueError('XYZ 输入方向已过期，已停止')
        return self.axes, self.revision
