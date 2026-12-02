"""Cartesian jog intent including pose-dependent RPY angular vectors."""
import math
from agx_arm_ctrl.servo_cartesian_intent import CartesianCommandIntent as XYZIntent


class CartesianCommandIntent(XYZIntent):
    def update(self, linear, angular, now):
        if (len(linear)!=3 or len(angular)!=3
                or not all(math.isfinite(v) for v in [*linear,*angular,now])
                or self.updated_at is not None and now<=self.updated_at):
            raise ValueError('末端输入方向或时序无效')
        if not any(linear) and (any(angular) or self.mode=='rpy'):
            new=tuple(angular)
            product=math.sqrt(sum(v*v for v in self.axes)*sum(v*v for v in new))
            changed=(self.mode!='rpy' or bool(any(new))!=bool(any(self.axes))
                     or product>0 and sum(a*b for a,b in zip(self.axes,new))<.5*product)
            if changed:self.revision+=1
            self.mode='rpy';self.axes=new;self.updated_at=now
            self.signature=tuple(0 if v==0 else 1 if v>0 else -1 for v in new)
            return
        super().update(linear,angular,now)

    def snapshot(self, now):
        if self.mode!='rpy':return super().snapshot(now)
        if not math.isfinite(now) or now<self.updated_at or now-self.updated_at>self.timeout:
            raise ValueError('RPY 输入方向已过期，已停止')
        return self.axes,self.revision
