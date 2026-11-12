"""Bounded valve/rotation jobs; limits use measured motor feedback."""
import math
from .protocol import number


class RotationJob:
    def __init__(self, data, limits, feedback, now, *, continuous=False):
        self.mode=data.get('finish_mode')
        if self.mode not in ('time','turns','valve'):raise ValueError('请选择按时间、按圈数或阀门扭矩停止')
        # Only the authenticated RC controller selects this internal mode.
        # Web rotation jobs retain their existing duration and turn limits.
        if continuous:self.mode='continuous'
        self.rpm=number(data.get('rpm',10))
        self.direction=data.get('direction')
        if self.direction not in ('positive','negative'):raise ValueError('请选择正转或反转')
        self.sign=1 if self.direction=='positive' else -1
        self.velocity=self.sign*self.rpm*2*math.pi/60
        # Keep the possible feedback travel below half the modulo range.
        if not 0<abs(self.velocity)<=min(limits['v_max'],limits['p_max']/1.6):raise ValueError('转速超出反馈可可靠计圈的范围')
        self.seconds=None if continuous else number(data.get('duration_s',120))
        if not continuous and not 0<self.seconds<=600:raise ValueError('最长运行时间应在 0–600 秒内')
        self.turn_limit=None if continuous else number(data.get('turns',20))
        if not continuous and not 0<self.turn_limit<=1000:raise ValueError('圈数应在 0–1000 内')
        self.torque_limit=number(data.get('torque_stop_nm'))
        if not 0<self.torque_limit<=limits['t_max']:raise ValueError('停止扭矩必须大于 0 且不超过电机映射范围')
        self.kd=number(data.get('kd',2))
        if not 0<self.kd<=5:raise ValueError('Kd 应在 0–5 内')
        if abs(feedback['torque_nm'])>=self.torque_limit:raise ValueError('当前扭矩已达到停止阈值，请先检查负载')
        if self.mode=='turns' and self.seconds < self.turn_limit*60/self.rpm:
            raise ValueError(f'按当前转速完成圈数至少需要 {self.turn_limit*60/self.rpm:.1f} 秒，请增加最长时间')
        # Bounded integral speed correction, starting from zero on every job.
        self.assist=0.;self.assist_at=now
        self.assist_cap=min(2.,self.torque_limit*.8)
        self.pm=limits['p_max'];self.last_position=feedback['position_rad']
        self.started=now;self.last_feedback=now;self.last_motion=now
        self.travel=0.;self.motion_mark=0.;self.elapsed=0.;self.actual_rpm=0.;self.peak_torque=0.
        self.running=True;self.reason=None

    def observe(self, f, at, now):
        self.elapsed=now-self.started
        self.peak_torque=max(self.peak_torque,abs(f['torque_nm']))
        if abs(f['torque_nm'])>=self.torque_limit:return '达到设定扭矩阈值'
        if not f.get('enabled'):return '电机反馈未保持使能'
        if at>self.last_feedback:
            dt=at-self.last_feedback
            delta=(f['position_rad']-self.last_position+self.pm)%(2*self.pm)-self.pm
            if abs(delta)>max(.1,(abs(self.velocity)*2+.5)*dt):return '位置反馈跳变，停止计圈'
            if abs(f['velocity_rad_s'])>abs(self.velocity)*2+.5:return '实际转速异常'
            self.travel+=delta;self.last_position=f['position_rad'];self.last_feedback=at
            self.actual_rpm=f['velocity_rad_s']*60/(2*math.pi)
            if abs(self.travel-self.motion_mark)>=.002:
                self.motion_mark=self.travel;self.last_motion=now
        directed=self.travel*self.sign
        if directed<-.1:return '实际旋转方向与设定不一致'
        if self.mode in ('turns','valve') and directed>=self.turn_limit*2*math.pi:
            return '达到目标圈数' if self.mode=='turns' else '达到最大圈数，未确认阀门到位'
        if self.seconds is not None and self.elapsed>=self.seconds:
            return '达到设定时间' if self.mode=='time' else '达到最长运行时间，目标未完成'
        if now-self.last_motion>=5:return '连续 5 秒无实际转动'
        return None

    def control_torque(self, f, now):
        dt=max(0.,min(.1,now-self.assist_at));self.assist_at=now
        error=self.velocity-f['velocity_rad_s']
        # Ki=2; slew limit 0.5 Nm/s; never integrate opposite to requested travel.
        change=max(-.5*dt,min(.5*dt,2.*error*dt))
        directed=max(0.,min(self.assist_cap,self.sign*(self.assist+change)))
        self.assist=self.sign*directed
        # Reserve headroom for the drive's Kd term (software command estimate).
        base=self.kd*error
        bound=self.torque_limit*.8
        return max(-bound-base,min(bound-base,self.assist))

    def finish(self, reason, now):
        self.running=False;self.reason=reason;self.elapsed=now-self.started

    def snapshot(self):
        return dict(finish_mode=self.mode,direction=self.direction,target_rpm=self.rpm,
                    duration_s=self.seconds,target_turns=self.turn_limit,torque_stop_nm=self.torque_limit,
                    actual_turns=self.travel*self.sign/(2*math.pi),actual_rpm=self.actual_rpm,
                    elapsed_s=self.elapsed,peak_torque_nm=self.peak_torque,running=self.running,stop_reason=self.reason)
