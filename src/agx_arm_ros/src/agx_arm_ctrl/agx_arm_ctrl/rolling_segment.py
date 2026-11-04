"""Finite C2 quintic jog segments, independent of ROS and hardware."""
import math


def _bernstein(points, u):
    degree=len(points)-1
    return sum(math.comb(degree,i)*(1-u)**(degree-i)*u**i*p for i,p in enumerate(points))


class RollingSegment:
    """Replan from sampled position, velocity AND acceleration.

    Every finite segment ends with zero velocity and acceleration. Complete
    position/velocity hulls are checked, not merely sampled endpoints.
    """
    def __init__(self, positions, now):
        self.start=float(now)
        self.duration=.10
        self.controls=[(float(q),)*6 for q in positions]
        self._cache_coefficients()
        if not math.isfinite(self.start) or not all(math.isfinite(q) for q in positions):
            raise ValueError('Invalid rolling trajectory origin')

    def _cache_coefficients(self):
        # Work in offsets from p0 to avoid cancellation of absolute angles.
        self.coefficients=[]
        for p in self.controls:
            d1,d2,d3,d4,d5=(x-p[0] for x in p[1:])
            self.coefficients.append((p[0],5*d1,10*(d2-2*d1),
                10*(d3-3*d2+3*d1),5*(d4-4*d3+6*d2-4*d1),
                d5-5*d4+10*d3-10*d2+5*d1))

    def state(self, now):
        if not math.isfinite(now) or now<self.start:
            raise ValueError('Invalid rolling trajectory clock')
        u=min(1.,(now-self.start)/self.duration)
        if u>=1.:
            return [p[-1] for p in self.controls],[0.]*len(self.controls),[0.]*len(self.controls)
        q,v,a=[],[],[]
        inv=1./self.duration
        for p,c1,c2,c3,c4,c5 in self.coefficients:
            q.append(p+u*(c1+u*(c2+u*(c3+u*(c4+u*c5)))))
            v.append((c1+u*(2*c2+u*(3*c3+u*(4*c4+u*5*c5))))*inv)
            a.append((2*c2+u*(6*c3+u*(12*c4+u*20*c5)))*inv*inv)
        return q,v,a

    def sample(self, now):
        q,v,_=self.state(now)
        return q,v

    def replace(self, target, now, actual, limits, ceilings, feedback_leash=0.02):
        q,v,a=self.state(now)
        if not (len(target)==len(q)==len(actual)==len(limits)==len(ceilings)):
            raise ValueError('Invalid rolling trajectory dimensions')
        if not all(math.isfinite(x) for x in [*target,*actual,*ceilings,*[x for pair in limits for x in pair]]):
            raise ValueError('Nonfinite rolling trajectory input')
        if any(c<=0 for c in ceilings):
            raise ValueError('Invalid rolling velocity bound')
        for duration in (.10,):
            controls=[(p,p+speed*duration/5,
                       p+2*speed*duration/5+acc*duration**2/20,end,end,end)
                      for p,speed,acc,end in zip(q,v,a,target)]
            valid=True
            for points,measured,(lo,hi),cap in zip(controls,actual,limits,ceilings):
                if any(not lo<=p<=hi or abs(p-measured)>feedback_leash for p in points):
                    valid=False;break
                if any(abs(5*(y-x)/duration)>cap+1e-9 for x,y in zip(points,points[1:])):
                    valid=False;break
            if valid:
                self.start,self.duration,self.controls=now,duration,controls
                self._cache_coefficients()
                return
        raise ValueError('连续短轨迹无法满足关节速度或位置保护，已停止')
