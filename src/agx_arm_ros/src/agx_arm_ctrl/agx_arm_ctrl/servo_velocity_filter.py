"""Time-based vector filtering of validated Servo velocity estimates."""
import math


class ServoVelocityFilter:
    def __init__(self, size, tau=.09):
        if size<=0 or not math.isfinite(tau) or not 0<tau<=.09:
            raise ValueError('Invalid velocity filter configuration')
        self.tau=tau
        self.first=[0.]*size
        self.second=[0.]*size
        self.reversals=0

    def update(self, velocity, dt, *, detect_reversal=True):
        if (len(velocity)!=len(self.first) or not math.isfinite(dt) or not 0<dt<=.2
                or not all(math.isfinite(v) for v in velocity)):
            raise ValueError('Invalid velocity filter input')
        # A Servo zero/halt must not acquire a filter tail. Explicit operator
        # stop closes the driver gate independently of this filter.
        if all(v==0. for v in velocity):
            self.first=[0.]*len(velocity);self.second=[0.]*len(velocity)
            return list(self.second)
        dot=sum(a*b for a,b in zip(velocity,self.second))
        new_norm=math.sqrt(sum(v*v for v in velocity))
        old_norm=math.sqrt(sum(v*v for v in self.second))
        norm=new_norm*old_norm
        if detect_reversal and old_norm>1e-4 and new_norm>max(1e-4,.25*old_norm) and dot < -.5*norm:
            # A coherent vector reversal must not keep commanding the old
            # direction while two filter stages discharge. C2 output remains
            # responsible for a bounded physical change in velocity.
            self.first=[0.]*len(velocity)
            self.second=[0.]*len(velocity)
            self.reversals+=1
        alpha=-math.expm1(-dt/self.tau)
        self.first=[a+alpha*(b-a) for a,b in zip(self.first,velocity)]
        self.second=[a+alpha*(b-a) for a,b in zip(self.second,self.first)]
        return list(self.second)
