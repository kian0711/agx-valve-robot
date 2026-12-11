"""Direction-preserving rate reduction before integrated jog targets hit limits."""
import math


def limit_approach_velocity(names, velocities, reference, actual, limits, dt,
                            reserve=.002, slowdown=math.radians(1.)):
    """Reduce all rates together, considering both measured and commanded lead.

    This does not admit out-of-bounds inputs or change the hard limits. Raw
    Servo frames and the final integrated target still pass the original guards.
    """
    if (len(names) != len(velocities) or len(set(names)) != len(names)
            or set(names) != set(limits) or set(reference) != set(limits)
            or not set(limits).issubset(actual)):
        raise ValueError('限位减速关节维数不匹配')
    if (not all(math.isfinite(x) for x in (dt, reserve, slowdown))
            or not 0 < dt <= .2 or reserve < 0 or slowdown <= reserve):
        raise ValueError('限位减速参数无效')
    scale = 1.
    for name, velocity in zip(names, velocities):
        lo, hi = limits[name]
        commanded, measured = reference[name], actual[name]
        if (not all(math.isfinite(x) for x in (lo, hi, commanded, measured, velocity))
                or lo >= hi or not lo <= commanded <= hi or not lo <= measured <= hi):
            raise ValueError('限位减速位置无效：' + name)
        if abs(velocity) < 1e-9:
            continue
        distance = (hi-max(commanded, measured) if velocity > 0
                    else min(commanded, measured)-lo)
        available = max(0., distance-reserve)
        # Cover a finite rolling segment and rate-filter response before the
        # unchanged hard boundary. Never advance more than remaining space.
        zone = max(slowdown-reserve, abs(velocity)*.2)
        scale = min(scale, available/zone, available/(abs(velocity)*dt))
    return [v*scale for v in velocities], scale
