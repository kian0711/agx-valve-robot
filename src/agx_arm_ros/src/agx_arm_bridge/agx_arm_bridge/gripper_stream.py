"""Bounded velocity targets for the Nero gripper; no hardware on import.

SDK force range is 0..3 N. This is the SDK command parameter, not a
calibrated measurement of force at the fingers. Firmware protections stay on.
"""
import math
import time

MAX_FORCE = 3.0
APPROACH_FORCE = 1.0
CONTACT_FORCE = .7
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
        self.loaded_since = None
        self.blocked_owners = set()
        self.failure = ""
        self.enable_deadline = 0.
        self.frames_sent = 0
        self.last_sent_target = None
        self.settled_since = self.settled_at = None
        self.settled_width = None

    def observe_hold(self, width, stamp, now):
        """Observe fresh feedback only. Never send a frame while holding."""
        if not math.isfinite(width) or not 0 <= now - stamp <= .2:
            self.settled_since = self.settled_at = None
            return
        if (self.settled_at is None or not 0 <= stamp - self.settled_at <= .18
                or abs(width - self.settled_width) > .1):
            self.settled_since, self.settled_width = stamp, width
        self.settled_at = stamp

    def settled_for_release(self, width, stamp, now):
        # Under load the jaws can settle towards the commanded hold target.
        # Keep both ends bounded; never follow a slowly slipping object.
        self.observe_hold(width, stamp, now)
        if self.anchor is None or self.target is None or self.settled_since is None:
            return False
        return (stamp - self.settled_since >= .2
                and min(self.anchor, self.target) - .5 <= width <= max(self.anchor, self.target) + .5
                and abs(width - self.anchor) <= 1.5 and abs(width - self.target) <= 1.5)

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
            self.loaded_since = None
        if velocity > 0 and self.velocity <= 0 or velocity < 0 and self.velocity > 0:
            self.contact = False
            self.loaded_since = None
            self.anchor, self.stationary_at = width, now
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
        self.settled_since = self.settled_at = None
        self.velocity = 0.
        if self.contact and (self.anchor is None or abs(width - self.anchor) > .5
                             or abs(width - self.target) > self.lead + .2):
            self.contact = False
        if self.contact:
            return self.target, MAX_FORCE
        self.target = width
        return width, 1.0

    def tick(self, width, effort, now, *, feedback_at=None):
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
            self.loaded_since = None
        stationary = now - self.stationary_at
        # Loading, closing error and stationary feedback must all agree.
        gap = width - self.target
        # Do not boost on a single load spike or at the closed end stop.
        stamp = now if feedback_at is None else feedback_at
        if (self.velocity < 0 and width >= 1. and gap + 1e-6 >= min(.8, self.lead)
                and 0 <= now - stamp <= .12
                and abs(effort) >= CONTACT_FORCE):
            if self.loaded_since is None:
                self.loaded_since = stamp
            elif not self.contact and stationary >= .3 and stamp - self.loaded_since >= .15:
                self.contact = True
                # Avoid retaining the full travel lookahead at maximum force.
                self.target = max(self.target, width - 1.)
        else:
            self.loaded_since = None
        if self.contact:
            if abs(width - self.target) > self.lead + .2:
                raise ValueError("夹持位置发生变化，请重新确认抓取")
            return self.target, MAX_FORCE
        if abs(self.target - width) >= .8 and stationary > 1.0:
            reason = ('夹爪闭合受阻，未确认夹持力' if self.velocity < 0 else '夹爪张开受阻')
            raise ValueError(f'{reason}，实测 {width:.2f} mm，目标 {self.target:.2f} mm，'
                             f'力反馈 {effort:.2f} N，请检查实物')
        self.target = min(self.maximum, max(0., self.target + self.velocity * dt))
        self.target = min(width + self.lead, max(width - self.lead, self.target))
        return self.target, APPROACH_FORCE if self.velocity < 0 else 1.0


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
    relax = data.get('release_grasp') is True
    if not relax and velocity == 0 and data.get('client') == stream.owner:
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
    if relax:
        # A single low-force position command consumes this specific grasp.
        # Never enable, retry, or fall back to an absolute target on failure.
        width, seq = status.width * 1000., data.get('seq')
        if (velocity != 0 or was_active or waiting_enable or stream.failure
                or not status.driver_enable_status or not stream.contact
                or not stream.owner or not stream.owner.startswith('g11-gripper-')
                or data.get('client') != stream.owner or type(seq) is not int or seq <= stream.seq
                or not 0 <= width <= 100):
            raise ValueError('夹持会话已变化，请重新确认夹持及旋钮回中')
        if not stream.settled_for_release(width, node.gripper_at, now):
            raise ValueError('夹持开口仍在变化或超出保持范围，未放松')
        if not width + 5. <= (node.gripper_max_mm or 30.) <= 100.:
            raise ValueError('剩余开口不足 5 mm')
        node.gripper_command(dict(target_mm=width + 5., force_n=.5, seq=seq), allow_enable=False)
        return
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
    if stream is None:
        return
    if not stream.active:
        if stream.contact:
            status = node.gripper_status
            if status is not None and status.driver_enable_status:
                stream.observe_hold(status.width * 1000., node.gripper_at, now)
            else:
                stream.settled_since = stream.settled_at = None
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
        frame = stream.tick(status.width * 1000., status.force, now, feedback_at=node.gripper_at)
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
