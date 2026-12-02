"""Reject isolated reversal impulses without restarting a continuous jog."""
import math
from agx_arm_ctrl.servo_velocity_filter import ServoVelocityFilter as BaseFilter


class ServoVelocityFilter(BaseFilter):
    """Require two consecutive opposing vectors before reversal braking.

    A single opposing sample still goes through the normal bounded low-pass
    update. Zero/halt frames reset immediately; lease and position guards live
    outside this filter and are not delayed. Confirmed reversals clear both
    filter stages before the driver performs its existing measured hold.
    """
    def __init__(self, size, tau=.09):
        super().__init__(size, tau)
        self.reversals = 0
        self.reversal_candidate = None
        self.suppressed_reversals = 0

    def update(self, velocity, dt, *, detect_reversal=True):
        if (len(velocity) != len(self.first) or not math.isfinite(dt) or not 0 < dt <= .2
                or not all(math.isfinite(v) for v in velocity)):
            raise ValueError('Invalid velocity filter input')
        if all(v == 0. for v in velocity):
            self.first = [0.] * len(velocity)
            self.second = [0.] * len(velocity)
            self.reversal_candidate = None
            return list(self.second)
        dot = sum(a*b for a,b in zip(velocity, self.second))
        new_norm = math.sqrt(sum(v*v for v in velocity))
        old_norm = math.sqrt(sum(v*v for v in self.second))
        opposing = (detect_reversal and old_norm > 1e-4 and new_norm > max(1e-4, .25*old_norm)
                    and dot < -.5*new_norm*old_norm)
        candidate = self.reversal_candidate
        if opposing and candidate is not None and sum(a*b for a,b in zip(velocity,candidate)) > 0:
            self.first = [0.] * len(velocity)
            self.second = [0.] * len(velocity)
            self.reversals += 1
            self.reversal_candidate = None
        elif opposing:
            self.reversal_candidate = list(velocity)
            self.suppressed_reversals += 1
        else:
            self.reversal_candidate = None
        previous = list(self.second)
        alpha = -math.expm1(-dt/self.tau)
        self.first = [a+alpha*(b-a) for a,b in zip(self.first,velocity)]
        self.second = [a+alpha*(b-a) for a,b in zip(self.second,self.first)]
        # A large impulse may overcome the filter in one sample. Never emit
        # an unconfirmed reversed output: take the existing brake immediately.
        if opposing and self.reversal_candidate is not None and sum(a*b for a,b in zip(previous,self.second)) <= 0:
            self.first = [0.] * len(velocity)
            self.second = [0.] * len(velocity)
            self.reversal_candidate = None
            self.reversals += 1
        return list(self.second)
