"""Time-based vector filtering of validated Servo velocity estimates."""
import math


class ServoVelocityFilter:
    def __init__(self, size, tau=.09):
        if size<=0 or not math.isfinite(tau) or not 0<tau<=.09:
            raise ValueError('Invalid velocity filter configuration')
        self.tau=tau
        self.first=[0.]*size
        self.second=[0.]*size

    def update(self, velocity, dt):
        if (len(velocity)!=len(self.first) or not math.isfinite(dt) or not 0<dt<=.2
                or not all(math.isfinite(v) for v in velocity)):
            raise ValueError('Invalid velocity filter input')
        # A Servo zero/halt must not acquire a filter tail. Explicit operator
        # stop closes the driver gate independently of this filter.
        if all(v==0. for v in velocity):
            self.first=[0.]*len(velocity);self.second=[0.]*len(velocity)
            return list(self.second)
        alpha=-math.expm1(-dt/self.tau)
        self.first=[a+alpha*(b-a) for a,b in zip(self.first,velocity)]
        self.second=[a+alpha*(b-a) for a,b in zip(self.second,self.first)]
        return list(self.second)
