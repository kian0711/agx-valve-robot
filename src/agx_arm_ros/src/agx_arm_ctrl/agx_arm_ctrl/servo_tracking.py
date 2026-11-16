"""Feedback-aware rate scaling; hard position/velocity guards remain separate."""
import math


class ServoTrackingGovernor:
    def __init__(self, size, feedback_leash):
        if type(size) is not int or size <= 0 or not math.isfinite(feedback_leash) or feedback_leash <= 0:
            raise ValueError('连续跟随参数无效')
        self.size = size
        self.leash = feedback_leash
        self.slow_lead = feedback_leash * .25
        self.max_lead = feedback_leash * .5
        self.stall_seconds = .5
        self.progress = [None] * size
        self.last_at = None
        self.scale = 1.
        self.lead = 0.

    def update(self, velocities, reference, actual, now, dt):
        if not (len(velocities) == len(reference) == len(actual) == self.size):
            raise ValueError('连续跟随维数无效')
        if (not all(math.isfinite(v) for v in [*velocities, *reference, *actual, now, dt])
                or not 0 < dt <= .2 or self.last_at is not None and now <= self.last_at):
            raise ValueError('连续跟随数据或时序无效')
        leads = [r-a for r, a in zip(reference, actual)]
        if any(abs(v) > self.leash for v in leads):
            raise ValueError('连续跟随目标已超出实测位置保护，已停止')
        scale, progress = 1., list(self.progress)
        for i, (velocity, lead, measured) in enumerate(zip(velocities, leads, actual)):
            if abs(velocity) < 1e-9:
                progress[i] = None
                continue
            direction = 1 if velocity > 0 else -1
            ahead = direction * lead
            # Taper all joint rates together to retain the Cartesian direction.
            # Never project a growing target past half the unchanged hard leash.
            scale = min(scale, max(0., (self.max_lead-ahead) / (self.max_lead-self.slow_lead)),
                        max(0., (self.max_lead-ahead) / (abs(velocity)*dt)))
            if ahead >= self.slow_lead:
                anchor = progress[i]
                minimum_progress = min(.001, max(.00001, abs(velocity)*self.stall_seconds*.25))
                if anchor is None or anchor[0] != direction or direction*(measured-anchor[1]) >= minimum_progress:
                    progress[i] = (direction, measured, now)
                elif now-anchor[2] >= self.stall_seconds:
                    raise ValueError('关节连续跟随无进展，已停止')
            else:
                progress[i] = None
        self.progress, self.last_at = progress, now
        self.scale, self.lead = scale, max(abs(v) for v in leads)
        return [v*scale for v in velocities]
