"""Deterministic fixtures and legacy field translation for isolated consumers only."""
from dataclasses import replace

from .offline_feedback import MS, Observation, uint
from .offline_arm import SimArm


class Replay:
    """Virtual time. Only explicit sample() calls refresh evidence."""

    def __init__(self, capacity=8):
        self.now = 10**9
        self.observation = Observation()
        self.arm = SimArm(lambda: self.now, lambda: self.observation, capacity)

    def advance(self, ms):
        if not uint(ms):
            raise ValueError("invalid interval")
        self.now += ms * MS

    def sample(self, **overrides):
        """Synthetic healthy fixture, never a fallback in the adapter."""
        t = self.now
        self.observation = replace(Observation(
            joints_ns=t, status_ns=t, tcp_ns=t, grip_ns=t, guard_ns=t,
            chassis_clear=True, supervised=True, legacy_ok=True, boot_ready=True,
            mode=1, error=0, arm_status=0, comm_fault=False,
            position=(0.,) * 7, velocity=(0.,) * 7,
            xyz=(.3, 0., .2), xyzw=(0., 0., 0., 1.),
            servo_active=False, controller_active=False,
            arm_busy=False, arm_holding=False, teach_active=False,
            teach_pending=False, saved_pose_active=False,
            width_mm=40., gripper_enabled=True, gripper_fault=False, stall_protected=False,
            gripper_busy=False, holding=False, stream_error=""), **overrides)
        return self.arm.tick()

    def session(self, source="G11", seq=7, *, client=None, centered=True, allow_all=False, fixed_button=False):
        """Test harness simulates a successful trusted login and explicit arming."""
        key = self.arm.bind(source, client or "fixture-" + source, f"sim-{source}-{seq}",
                            seq, authorized=True, centered=centered, allow_all=allow_all,
                            fixed_button=fixed_button)
        return Adapter(self.arm, key)

    def stable(self, stop_id, *, slow=False):
        """Inject new, distinct seven-joint measurements at the fast or slow threshold."""
        intervals = [20] + [100] * 10 if slow else [20, 100, 100, 120]
        for delta in intervals:
            self.advance(delta)
            ack = self.sample(closed_stop_id=stop_id, closures_ok=True,
                              velocity=((.03 if slow else .005),) * 7)
        return ack


class Adapter:
    """Trusted harness binding plus v1 request envelope. No send/network methods."""

    def __init__(self, arm, key):
        self.arm, self.key = arm, key
        self.frame = 0

    def packet(self, **fields):
        key = self.key
        return dict(fields, instance=key.instance, session=key.session, client=key.client, seq=key.seq,
                    received_ns=self.arm.clock())

    def request(self, path, *, defer=False, **fields):
        return self.arm.submit(self.key, path, self.packet(**fields), defer=defer)

    def legacy(self, data, *, http=False):
        """Adapt one previously authenticated legacy event. No identity from payload."""
        key, cmd = self.key, data.get("cmd")
        seq = data.get("seq")
        if (data.get("client") != key.client or not uint(seq)
                or (cmd != "gripper_velocity" and seq != key.seq)):
            raise ValueError("wrong legacy identity")
        if cmd in ("stop", "jog_stop"):
            return self.request("arm/stop", scope="all" if cmd == "stop" else "session")
        if cmd == "gripper_velocity":
            self.frame += 1
            return self.request("gripper/velocity", frame=self.frame, original_seq=seq,
                                velocity_mm_s=data["velocity_mm_s"], lead_mm=data["lead_mm"])
        if cmd not in ("jog_start", "joint_start", "jog_heartbeat"):
            raise ValueError("unsupported legacy operation")
        if ((cmd != "jog_heartbeat" or http) and data.get("release_protocol") != 3
                or http and data.get("transport") != "http_hold"):
            raise ValueError("release protocol")
        self.frame += 1
        if "joystick_space" in data:
            if cmd == "joint_start" or key.fixed_button:
                raise ValueError("invalid vector binding")
            path, space = "arm/jog", data["joystick_space"]
            fields = dict(frame=data["joystick_frame"], axes=data["joystick_axes"],
                          space=space, speed_mm_s=data["speed_mm_s"], speed_deg_s=data["speed_deg_s"])
        elif cmd == "joint_start":
            path, space = "arm/joint_jog", "joint"
            fields = dict(frame=self.frame, joint_name=data["joint"],
                          direction=data["direction"], speed_deg_s=data["speed_deg_s"])
        elif cmd == "jog_start":
            if not key.fixed_button:
                raise ValueError("requires fixed button binding")
            axis, direction = data["axis"], data["direction"]
            if not uint(axis) or axis > 5 or type(direction) is not int or direction not in (-1, 1):
                raise ValueError("invalid axis")
            space = "xyz" if axis < 3 else "rpy"
            axes = [0, 0, 0]
            axes[axis % 3] = direction
            path = "arm/jog"
            fields = dict(frame=self.frame, space=space, axes=axes,
                          speed_mm_s=data["speed_mm_s"], speed_deg_s=data["speed_deg_s"])
        else:
            return self.request("arm/heartbeat", frame=self.frame)
        packet = self.packet(**fields)
        if cmd != "jog_heartbeat":
            start = self.request("arm/session", op="begin", space=space)
            if start["phase"] != "accepted" or start["reason"]:
                return start
        return self.arm.submit(key, path, packet)


def read_fixture():
    """Standalone, detached Web/G11 snapshot with observed_ns. No polling loop."""
    replay = Replay()
    replay.sample()
    return replay.arm.snapshot()


def display_records(view):
    """Yield the (path, header, data) triples accepted by the Web display cache."""
    for path in ("arm/state", "arm/feedback", "gripper/state", "arm/events"):
        for item in view[path] if path == "arm/events" else (view[path],):
            yield path, item["header"], {k: v for k, v in item.items() if k != "header"}
