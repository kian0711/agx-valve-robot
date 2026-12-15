"""Bounded velocity targets for the Nero gripper; no hardware on import.

SDK force range is 0..3 N. This is the SDK command parameter, not a
calibrated measurement of force at the fingers. Firmware protections stay on.
"""
import math
import time

MAX_FORCE = 3.0
MAX_SPEED = 20.0
LEASE = .35

class Stream:
    def __init__(self):
        self.active = False
        self.contact = False
        self.owner = None
        self.seq = -1
        self.velocity = 0.
        self.target = None
        self.deadline = 0.
        self.last = 0.
        self.anchor = None
        self.stationary_at = 0.
        self.blocked_owners = set()
        self.failure = ""
        self.enable_deadline = 0.
        self.frames_sent = 0
        self.last_sent_target = None

    def command(self, owner, seq, velocity, width, maximum, lead, now):
        if not isinstance(owner, str) or not 1 <= len(owner) <= 100:
            raise ValueError('invalid gripper session')
        if type(seq) is not int or seq < 0 or (owner == self.owner and seq <= self.seq):
            raise ValueError('replayed gripper input')
        if not all(type(v) in (float, int) and math.isfinite(v) for v in (velocity, width, maximum, lead)):
            raise ValueError('nonfinite gripper input')
        if abs(velocity) > MAX_SPEED or not .1 <= lead <= 5 or not 0 <= width <= maximum <= 100:
            raise ValueError('gripper limits exceeded')
        if self.active and (now >= self.deadline or owner != self.owner):
            raise ValueError('gripper lease expired or owned by another session')
        if velocity and owner in self.blocked_owners:
            raise ValueError(self.failure or '夹爪会话已停止，请关闭再开启并回中')
        if owner == self.owner and not velocity:
            self.seq = seq
            return self.release(width)
        if not velocity:
            return None
        if not self.active:
            if self.contact and (self.anchor is None or abs(width - self.anchor) > .5):
                self.contact = False
            self.target = width if not self.contact else self.target
            self.last = now
            self.anchor, self.stationary_at = width, now
        if velocity > 0 and self.velocity <= 0 or velocity < 0 and self.velocity > 0:
            self.contact = False
            self.target = width
        self.failure = ""
        self.owner, self.seq = owner, seq
        self.velocity, self.maximum, self.lead = velocity, maximum, lead
        self.deadline, self.active = now + LEASE, True
        return None

    def release(self, width, expired=False):
        if expired and self.owner:
            self.failure = "夹爪控制心跳中断，已保持当前位置；请关闭再开启"
            self.blocked_owners.add(self.owner)
            if len(self.blocked_owners) > 256:
                raise ValueError('too many expired sessions; restart controller')
        self.active = False
        self.velocity = 0.
        if self.contact and (self.anchor is None or abs(width - self.anchor) > .5
                             or abs(width - self.target) > self.lead + .2):
            self.contact = False
        if self.contact:
            return self.target, MAX_FORCE
        self.target = width
        return width, 1.0

    def tick(self, width, effort, now):
        if not self.active:
            return None
        if not math.isfinite(width) or not math.isfinite(effort) or not 0 <= width <= self.maximum:
            raise ValueError('invalid gripper feedback')
        if now >= self.deadline:
            return self.release(width, expired=True)
        if now - self.last < .045:
            return None
        dt = min(.05, max(0., now - self.last))
        self.last = now
        if self.anchor is None or abs(width - self.anchor) > .15:
            self.anchor, self.stationary_at = width, now
        stationary = now - self.stationary_at
        # Loading, closing error and stationary feedback must all agree.
        gap = width - self.target
        if self.velocity < 0 and gap >= .8 and stationary >= .3 and abs(effort) >= 2.4:
            self.contact = True
        if self.contact:
            if abs(width - self.target) > self.lead + .2:
                raise ValueError("夹持位置发生变化，请重新确认抓取")
            return self.target, MAX_FORCE
        if abs(self.target - width) >= .8 and stationary > 1.0:
            raise ValueError('夹爪停止移动但未确认夹持力，请检查实物')
        self.target = min(self.maximum, max(0., self.target + self.velocity * dt))
        self.target = min(width + self.lead, max(width - self.lead, self.target))
        return self.target, MAX_FORCE if self.velocity < 0 else 1.0


def handle(node, data):
    now = time.monotonic()
    if now - data.get('_gripper_received_at', 0.) > .25:
        raise ValueError('夹爪输入已过期')
    stream = getattr(node, 'gripper_stream', None)
    if stream is None:
        stream = node.gripper_stream = Stream()
    velocity = data.get('velocity_mm_s')
    was_active = stream.active
    waiting_enable = bool(stream.enable_deadline)
    if velocity == 0 and data.get('client') == stream.owner:
        status = node._gripper_ready(allow_disabled=waiting_enable)
    else:
        node._healthy()
        node.assert_limits_ready()
        status = node._gripper_ready(allow_disabled=waiting_enable or not was_active)
        if (node.hold_active or node.busy or node.arm_action_active or node.gripper_action_active
                or node.teach_active or node.teach_pending or node.xyz_active
                or node.status.motion_status != 0 or node.status.ctrl_mode != 1
                or any(abs(v) > .1 for v in node.joints.velocity)
                or (node.gripper_busy and not stream.active)):
            raise ValueError('机械臂或其他夹爪操作正忙')
    frame = stream.command(data.get('client'), data.get('seq'), velocity,
                           status.width * 1000., node.gripper_max_mm or 30.,
                           data.get('lead_mm', 5.), now)
    node.gripper_busy = stream.active
    node.gripper_seq = data.get('seq')
    if not status.driver_enable_status and not was_active and stream.active:
        # First authenticated operator deflection enables at the measured width.
        # No travel target is sent until a NEW enabled feedback frame arrives.
        stream.enable_deadline = now + .8
        node.gripper_enable_until = stream.enable_deadline
        node._send_gripper_can(status.width * 1000., 1.)
    elif not stream.active and stream.enable_deadline:
        node.gripper_busy = True
        node._hold_gripper()
        stream.enable_deadline = 0.
        frame = None
    if frame is not None:
        node._send_gripper_can(*frame)
    node.emit({'type':'gripper','state':('enabling' if stream.enable_deadline else 'streaming') if stream.active else 'holding',
               'seq':data.get('seq'), 'grasp_holding':stream.contact})


def tick(node, now):
    stream = getattr(node, 'gripper_stream', None)
    if stream is None or not stream.active:
        return
    try:
        node._healthy()
        status = node._gripper_ready(allow_disabled=bool(stream.enable_deadline))
        if (node.status.ctrl_mode != 1 or node.status.motion_status != 0
                or node.hold_active or node.busy or node.arm_action_active
                or node.gripper_action_active or node.teach_active or node.teach_pending
                or node.xyz_active or any(abs(v) > .1 for v in node.joints.velocity)):
            raise ValueError('机械臂状态改变，停止夹爪移动')
        if stream.enable_deadline:
            if now >= stream.deadline:
                raise TimeoutError('使能期间遥控心跳中断，已取消')
            if now >= stream.enable_deadline:
                if not status.driver_enable_status and status.width == status.force == 0:
                    raise TimeoutError('未收到夹爪使能确认，开度与力度均为零，请检查夹爪指示灯、末端供电和连接线')
                raise TimeoutError('未收到夹爪使能确认，请检查厂家通信状态')
            if not status.driver_enable_status:
                stream.last = now
                return
            stream.enable_deadline = 0.
            node.gripper_enable_until = 0.
            stream.target = status.width * 1000.
            stream.anchor, stream.stationary_at = stream.target, now
            stream.last = now
            return
        frame = stream.tick(status.width * 1000., status.force, now)
        if frame is not None:
            node._send_gripper_can(*frame)
            stream.frames_sent += 1
            stream.last_sent_target = frame[0]
        node.gripper_busy = stream.active
    except Exception as exc:
        stream.failure = str(exc)
        node._hold_gripper()
        stream.enable_deadline = 0.
        node.emit({'type':'gripper','state':'failed','seq':node.gripper_seq,'message':str(exc)})
