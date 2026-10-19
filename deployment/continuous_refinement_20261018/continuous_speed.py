"""Common velocity scaling for the existing 50 Hz Cartesian Servo stream."""
import math


def directional_scale(actual, velocity, limits, slowdown=math.radians(1.), margin=.002):
    """Slow only outward motion; apply one scalar to preserve Cartesian direction."""
    scale=1.
    for name,(lo,hi) in limits.items():
        q=actual.get(name);v=velocity.get(name,0.)
        if q is None or not math.isfinite(q) or not math.isfinite(v):
            raise ValueError('连续控制关节反馈无效：'+name)
        if not lo<=q<=hi:
            raise ValueError('连续控制关节已超限：'+name)
        if abs(v)<1e-8:continue
        distance=(hi-q) if v>0 else (q-lo)
        scale=min(scale,max(0.,min(1.,(distance-margin)/(slowdown-margin))))
    return scale


def ramp_speed(current, target, acceleration, dt):
    if not all(math.isfinite(v) for v in (current,target,acceleration,dt)) or target<0 or current<0 or acceleration<=0 or dt<0:
        raise ValueError('连续控制速度渐变参数无效')
    step=acceleration*min(dt,.05)
    return max(0.,current+max(-step,min(step,target-current)))
