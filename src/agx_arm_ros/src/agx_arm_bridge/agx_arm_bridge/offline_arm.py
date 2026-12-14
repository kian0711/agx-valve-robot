"""Offline adapter for injected time, trusted samples and v1 display records."""
from copy import deepcopy

from .arm_decision import ACTIONS, FRAMES, PREFIX, SPACES, ArmDecisionCore, Binding
from .offline_feedback import JOINTS, MS, fresh, uint


class SimArm:
    """Preserve the 2.1 harness API. No hardware, network or service lifecycle."""

    def __init__(self, clock_ns, observe, capacity=8, *, action_budget_ms=15000):
        self.clock = clock_ns
        self.observe = observe
        self.core = ArmDecisionCore(self._read, capacity, action_budget_ms=action_budget_ms)

    def _read(self):
        now = self.clock()
        try:
            sample = self.observe()
        except Exception:
            sample = None
        return now, sample

    @property
    def stop(self):
        return deepcopy(self.core.stop)

    @property
    def instance(self):
        return self.core.instance

    @property
    def owner(self):
        return self.core.owner

    @property
    def space(self):
        return self.core.space

    @property
    def action(self):
        return self.core.action

    @property
    def capacity(self):
        return self.core.capacity

    @property
    def action_budget_ms(self):
        return self.core.action_budget_ms

    def bind(self, source, client, session, seq, *, authorized, centered=False,
             allow_all=False, fixed_button=False):
        return self.core.bind(source, client, session, seq, authorized=authorized,
                              centered=centered, allow_all=allow_all, fixed_button=fixed_button)

    def disconnect(self, key):
        return self.core.disconnect(key)

    def tick(self):
        return self.core.tick()

    def submit(self, key, path, data, *, defer=False):
        return self.core.submit(key, path, data, defer=defer)

    def pump_one(self):
        return self.core.pump_one()

    def confirm_grip(self, key, frame, result, observed_ns):
        return self.core.confirm_grip(key, frame, result, observed_ns)

    def task_status(self, task):
        return self.core.task_status(task)

    def callback(self, key, task, phase, *, verified=False):
        return self.core.callback(key, task, phase, verified=verified)

    def events(self):
        return self.core.events()

    def latest(self):
        return self.core.latest()

    def snapshot(self):
        """Render one detached capture without polling the guard a second time."""
        view = self.core.capture()
        now, o, session = view["now"], view["observation"], view["owner"]
        state, reason, stop_id = session["state"], view["reason"], view["stop_id"]

        def header(stamp):
            known = uint(stamp) and stamp <= now
            return dict(source="Arm", instance=view["instance"], seq=view["serial"],
                        observed_ns=stamp if known else 0, valid=known,
                        age_ms=(now - stamp) // MS if known else 0)

        mode_fresh = fresh(o.status_ns, now, 800) and uint(o.mode)
        arm_stamp = oldest(o.joints_ns, o.status_ns, o.tcp_ns)
        arm = header(arm_stamp)
        arm["valid"] &= o.arm_fresh(now)
        head = header(oldest(arm_stamp, o.guard_ns))
        head["valid"] &= arm["valid"] and mode_fresh and fresh(o.guard_ns, now, 200)
        grip_head = header(o.grip_ns)
        grip_head["valid"] &= o.grip_fresh(now)
        grip = dict(width_mm=o.width_mm, enabled=o.gripper_enabled, fault=o.gripper_fault,
                    arm_busy=o.arm_busy, arm_holding=o.arm_holding, controller_active=o.controller_active,
                    teach_active=o.teach_active, teach_pending=o.teach_pending,
                    saved_pose_active=o.saved_pose_active,
                    stall_protected=o.stall_protected, busy=o.gripper_busy, stream_owner=o.stream_owner,
                    grasp_holding=o.holding, stream_error=o.stream_error, fresh=grip_head["valid"])
        # v1 gripper/state requires an Ack even before the first operation.
        # This sentinel explicitly represents missing evidence, never success.
        grip_event = view["last_grip"] or dict(session="none", client="none", seq=0,
                                             phase="unknown", reason="no_event")
        event = view["events"][-1]["event"] if view["events"] else {}
        telemetry = dict(fresh=o.arm_fresh(now), error=o.error, arm_status=o.arm_status,
                         stop_pending=bool(stop_id), communication_fault=o.comm_fault)
        legacy = dict(telemetry=telemetry, event=legacy_event(event, view["last_grip"]),
                      jog_session={k: v for k, v in session.items() if k != "session"},
                      boot_home=dict(ready=o.boot_ready is True), control_mode=o.mode if mode_fresh else None,
                      control_mode_fresh=mode_fresh, jog_ready=not reason, jog_reason=reason)
        result = {
            "arm/state": dict(header=head, ready=not reason, reason=reason, stop_pending=bool(stop_id),
                              mode=str(o.mode) if mode_fresh else "unknown", mode_fresh=mode_fresh,
                              session_state=state, boot_ready=o.boot_ready is True,
                              fault="" if o.healthy() else "feedback_fault_or_unknown",
                              owner=session, stop_id=stop_id,
                              stop_unknown=view["stop_unknown"],
                              fresh=telemetry["fresh"], error=o.error, arm_status=o.arm_status,
                              communication_fault=o.comm_fault),
            "arm/feedback": dict(header=arm, joint_names=JOINTS, position_rad=o.position,
                                 velocity_rad_s=o.velocity, tcp=dict(position_m=o.xyz,
                                 orientation_xyzw=o.xyzw, frame_id="base_link")),
            "gripper/state": dict(header=grip_head, event=grip_event, **grip),
            "arm/events": view["events"],
            "legacy_jog": legacy,
        }
        return result


def oldest(*stamps):
    return min(stamps) if all(map(uint, stamps)) else None


def legacy_event(event, grip):
    if not event:
        return {}
    phase = event["phase"]
    if event == grip and phase in ("accepted", "running", "canceling", "stopped"):
        return dict(type="gripper", state=event.get("frame_result", "unknown"),
                    seq=event.get("original_seq", event["seq"]), message=event["reason"])
    return dict(type="error" if phase in ("failed", "rejected", "unknown") else "jog",
                state={"canceling": "stopping", "running": "active"}.get(phase, phase),
                message=event["reason"], seq=event.get("original_seq", event["seq"]))
