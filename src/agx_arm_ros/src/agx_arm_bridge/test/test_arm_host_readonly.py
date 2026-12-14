"""Redacted legacy payload shapes. No node, ROS graph or device is created."""
from dataclasses import replace
import json
from math import ceil
import os
from time import perf_counter_ns, thread_time_ns
from types import SimpleNamespace as NS

import pytest

from agx_arm_bridge.arm_decision import ArmDecisionCore
from agx_arm_bridge.arm_host_readonly import ReadOnlyArmHost, SourceEvidence
from agx_arm_bridge.offline_feedback import JOINTS, MS


def bundle(t):
    names = tuple(reversed(JOINTS)) + ("gripper",)
    proof = SourceEvidence(
        joint_names=names, tcp_frame="base_link", raw_error=0, joints_ns=t,
        motor_ns=(t,) * 7, tcp_ns=t, status_ns=t, grip_ns=t, host_ns=t,
        chassis_ns=t, supervision_ns=t, admission_ns=t,
        chassis_clear=True, supervised=True, legacy_ok=True)
    status = NS(ctrl_mode=1, arm_status=0, err_status=0, communication_status_joint=[False] * 7,
                joint_angle_limit=[False] * 7)
    grip = dict(width_mm=42., fresh=True, busy=False, enabled=True, fault=False,
                stall_protected=False, stream_owner=None, stream_error="", grasp_holding=False)
    telemetry = dict(type="telemetry", fresh=True, p=[.3, .1, .2], q=[0, 0, 0, 1],
                     joints=dict.fromkeys(JOINTS + ("gripper",), 0.),
                     velocity=[.07, .06, .05, .04, .03, .02, .01, 0.],
                     arm_status=0, error=0, busy=None, holding=False, controller_active=False,
                     stop_pending=False, gripper=grip)
    full = dict(telemetry=telemetry, gripper_installed=True, control_mode=1, control_mode_fresh=True,
                boot_home=dict(ready=True), servo_driver_active=False, teach_active=False,
                teach_pending=False, saved_pose=dict(active=False), jog_ready=True,
                jog_session=dict(state="idle", space=None, client=None, seq=None))
    return full, status, proof


@pytest.fixture
def rig():
    clock = NS(now=10**10)
    host = ReadOnlyArmHost(lambda: clock.now, "producer")
    return clock, host, *bundle(clock.now)


def ingest(host, full, status, proof, seq=1):
    return host.ingest("producer", seq, full, status=status, evidence=proof)


def admission(host, space="xyz"):
    core = ArmDecisionCore(host.read_input)
    key = core.bind("Web", "client", "session", 1, authorized=True)
    return core.submit(key, "arm/session", dict(client="client", session="session", seq=1,
                       received_ns=host.read_input()[0], op="begin", space=space,
                       legacy_ok=True, chassis_clear=True, supervised=True))


def test_measured_velocity_order_snapshot_and_age(rig):
    clock, host, full, status, proof = rig
    proof = replace(proof, motor_ns=(clock.now - 7 * MS,) + proof.motor_ns[1:])
    assert ingest(host, full, status, proof)
    full["telemetry"]["velocity"][0] = 123
    status.communication_status_joint[0] = True
    assert admission(host)["phase"] == admission(host, "gripper")["phase"] == "accepted"
    v = host.snapshot()
    assert set(v) == {"arm/state", "arm/feedback", "gripper/state"}
    assert v["arm/feedback"]["velocity_rad_s"] == (.01, .02, .03, .04, .05, .06, .07)
    assert v["arm/state"]["header"]["age_ms"] == 7
    assert v["gripper/state"]["event"]["phase"] == "unknown"
    assert v["arm/state"]["owner"]["session"] is None
    v["arm/state"]["owner"]["client"] = "spoof"
    clock.now += 200 * MS
    next_view = host.snapshot()
    assert next_view["arm/state"]["owner"]["client"] is None
    assert next_view["arm/state"]["header"]["age_ms"] == 207
    assert not next_view["arm/state"]["ready"]
    assert not next_view["gripper/state"]["header"]["valid"]
    assert admission(host)["phase"] == "rejected"
    clock.now += 600 * MS
    assert not host.snapshot()["arm/feedback"]["header"]["valid"]


@pytest.mark.parametrize("field", list(SourceEvidence.__dataclass_fields__))
def test_missing_proof_cannot_be_supplied_by_display_or_command(rig, field):
    clock, host, full, status, proof = rig
    full.update(vars(proof), received_ns=clock.now, tcp_at=10., status_at=10., joints_at=10.)
    assert not ingest(host, full, status, replace(proof, **{field: None}))
    assert not host.snapshot()["arm/state"]["ready"]
    assert admission(host)["phase"] == "rejected"


def test_legacy_alone_cannot_create_sample_time_or_clear_a_fault(rig):
    clock, host, full, status, proof = rig
    assert not host.ingest("producer", 1, full, status=status)
    v = host.snapshot()
    assert not any(record["header"]["valid"] for record in v.values())
    assert v["arm/state"]["error"] is None
    assert v["arm/feedback"]["tcp"]["frame_id"] == ""
    assert not v["arm/feedback"]["velocity_rad_s"]
    assert not ingest(host, full, status, replace(proof, raw_error=None), 2)
    assert admission(host)["phase"] == "rejected"
    assert host.snapshot()["arm/state"]["error"] is None


@pytest.mark.parametrize("case", ["stale", "future", "zero", "mixed", "duplicate", "wrong_instance",
                                  "old_motor", "stale_guard", "no_frame", "bad_names", "short_velocity"])
def test_reject_late_incoherent_or_reordered_input(rig, case):
    clock, host, full, status, proof = rig
    assert ingest(host, full, status, proof)
    clock.now += 900 * MS
    full, status, new = bundle(clock.now)
    if case == "stale":
        new = replace(new, status_ns=clock.now - 800 * MS)
    if case == "future":
        new = replace(new, grip_ns=clock.now + 1)
    if case == "zero":
        new = replace(new, tcp_ns=0)
    if case == "mixed":
        new = replace(new, host_ns=proof.host_ns)
    if case == "old_motor":
        new = replace(new, motor_ns=new.motor_ns[:6] + (proof.motor_ns[6] - 1,))
    if case == "stale_guard":
        new = replace(new, supervision_ns=clock.now - 200 * MS)
    if case == "no_frame":
        new = replace(new, tcp_frame="camera")
    if case == "bad_names":
        new = replace(new, joint_names=JOINTS + ("joint1",))
    if case == "short_velocity":
        full["telemetry"]["velocity"].pop()
    assert not host.ingest("old" if case == "wrong_instance" else "producer",
                           1 if case == "duplicate" else 2, full, status=status, evidence=new)
    assert admission(host)["phase"] == "rejected"
    assert not host.snapshot()["arm/state"]["ready"]


@pytest.mark.parametrize("field", ["communication_status_joint", "joint_angle_limit"])
def test_status_bits_cannot_be_masked_by_zero_error(rig, field):
    _, host, full, status, proof = rig
    getattr(status, field)[4] = True
    ingest(host, full, status, proof)
    assert admission(host)["phase"] == "rejected"
    assert host.snapshot()["arm/state"]["communication_fault"] == (field == "communication_status_joint")


def test_fault_contact_and_events_are_not_synthesized(rig):
    _, host, full, status, proof = rig
    full["event"] = dict(type="gripper", state="streaming", seq=17)
    full["telemetry"]["gripper"].update(stream_owner="fixture", grasp_holding=True, fault=True,
                                          enabled=False, stream_error="fault")
    ingest(host, full, status, replace(proof, raw_error=47))
    v = host.snapshot()
    assert v["arm/state"]["error"] == 47
    g = v["gripper/state"]
    assert g["grasp_holding"] and g["fault"] and not g["enabled"] and g["stream_owner"] == "fixture"
    assert g["event"]["phase"] == "unknown" and "frame" not in g["event"]
    assert admission(host, "gripper")["phase"] == "rejected"


def test_stop_and_active_legacy_session_do_not_invent_ownership_or_completion(rig):
    clock, host, full, status, proof = rig
    full["jog_session"].update(state="stopping", client="old", seq=8)
    ingest(host, full, status, proof)
    state = host.snapshot()["arm/state"]
    assert state["stop_pending"] and state["stop_unknown"] and not state["ready"]
    assert state["owner"]["client"] == "old" and state["owner"]["session"] is None
    assert state["stop_id"] is None
    clock.now += MS
    ingest(host, *bundle(clock.now), seq=2)
    assert host.snapshot()["arm/state"]["stop_unknown"]
    assert admission(host)["phase"] == "rejected"


def test_loss_cancels_existing_core_and_restart_fences_old_callbacks(rig):
    clock, host, full, status, proof = rig
    assert ingest(host, full, status, proof)
    core = ArmDecisionCore(host.read_input)
    key = core.bind("Web", "c", "s", 1, authorized=True)
    p = dict(session="s", client="c", seq=1, received_ns=clock.now, op="begin", space="xyz")
    assert core.submit(key, "arm/session", p)["phase"] == "accepted"
    clock.now += 200 * MS
    assert core.tick()["phase"] == "canceling"
    host.close()
    assert not ingest(host, *bundle(clock.now), seq=2)
    clock.now += 1501 * MS
    assert core.tick()["phase"] == "unknown"
    restarted = ReadOnlyArmHost(lambda: clock.now, "next")
    assert not ingest(restarted, *bundle(clock.now), seq=3)
    assert restarted.snapshot()["arm/state"]["header"]["instance"] == "next"
    assert admission(restarted)["phase"] == "rejected"


def test_clock_rollback_retires_reader(rig):
    clock, host, full, status, proof = rig
    ingest(host, full, status, proof)
    clock.now -= 1
    with pytest.raises(ValueError):
        host.snapshot()
    clock.now += MS
    assert not ingest(host, *bundle(clock.now), seq=2)


def test_web_display_keeps_v1_projection_only(rig):
    from agx_studio_web.state_v1 import StateAdapter
    clock, host, full, status, proof = rig
    web = StateAdapter(lambda: clock.now)
    ingest(host, full, status, proof)
    for topic, header, data in host.records():
        assert web.publish(topic, header, data)
    rows = list(web._read({"arm", "gripper"}))
    assert len(rows) == 3
    assert all("owner" not in row["data"] and row["header"]["valid"] for row in rows)
    json.dumps(rows, allow_nan=False)


@pytest.mark.parametrize("case", ["ready", "boot", "fault", "stale", "limits", "teach", "stop", "busy"])
def test_real_host_projection_with_detached_node(monkeypatch, case):
    # Existing offline node fixture, genuine Bridge._healthy, snapshot and _jog_snapshot.
    from test_jog_status_projection import fixture
    from agx_arm_bridge import arm_bridge, arm_state
    node = fixture(monkeypatch)
    full, status, proof = bundle(10**10)
    node.status = status
    node.telemetry = full["telemetry"]
    node.joints = NS(name=proof.joint_names, position=[0.] * 8, velocity=node.telemetry["velocity"])
    node._healthy = lambda: arm_bridge.Bridge._healthy(node)
    if case == "boot":
        monkeypatch.setattr(arm_state, "boot_status", lambda: dict(ready=False, message="fixture"))
    if case == "stale":
        node.tcp_at = 0.
    if case == "fault":
        status.err_status = node.telemetry["error"] = 1
    if case == "limits":
        node.joints.position[2] = node.telemetry["joints"]["joint5"] = 10.
    if case == "teach":
        node.teach_active = True
    if case == "stop":
        node.stop_verifying = node.telemetry["stop_pending"] = True
    if case == "busy":
        node.joints.velocity[1] = .11
    legacy = arm_state.snapshot(node)
    compact = arm_state.snapshot(node, jog_only=True)
    legacy["jog_session"] = compact["jog_session"]
    host = ReadOnlyArmHost(lambda: 10**10, "producer")
    ingest(host, legacy, node.status, proof)
    state = host.snapshot()["arm/state"]
    assert state["ready"] == compact["jog_ready"] == (case == "ready")
    assert (admission(host)["phase"] == "accepted") == state["ready"]


def test_cost_of_ingest_and_three_records(rig, capsys):
    clock, host, full, status, proof = rig
    report = os.environ.get("ARM_HOST_TIMING") == "1"
    count = 3000 if report else 10
    cpu, wall = [], []
    for i in range(1, count + 101):
        clock.now += 50 * MS
        full, status, proof = bundle(clock.now)
        start = perf_counter_ns()
        before = thread_time_ns()
        good = ingest(host, full, status, proof, i)
        rows = list(host.records())
        used = thread_time_ns() - before
        elapsed = perf_counter_ns() - start
        assert good and len(rows) == 3
        if i > 100:
            cpu.append(used)
            wall.append(elapsed)
    if report:
        with capsys.disabled():
            for name, samples in (("cpu", cpu), ("wall", wall)):
                samples.sort()
                values = [sum(samples) / count] + [samples[ceil(count * p / 100) - 1] for p in (50, 95, 99)]
                print(name, "mean/p50/p95/p99 us", [round(v / 1000, 2) for v in values])


@pytest.mark.parametrize("field", ["supervised", "legacy_ok", "chassis_clear"])
def test_trusted_negative_gate_wins_over_healthy_projection(rig, field):
    _, host, full, status, proof = rig
    assert ingest(host, full, status, replace(proof, **{field: False}))
    assert not host.snapshot()["arm/state"]["ready"]
    assert admission(host)["phase"] == "rejected"


def test_replayed_stamp_revokes_fresh_sample_without_waiting_for_timeout(rig):
    clock, host, full, status, proof = rig
    assert ingest(host, full, status, proof)
    clock.now += MS
    full, status, newer = bundle(clock.now)
    assert not ingest(host, full, status, replace(newer, joints_ns=proof.joints_ns), seq=2)
    assert not host.snapshot()["arm/state"]["ready"]
    assert admission(host)["phase"] == "rejected"
    assert not ingest(host, full, status, newer, seq=2)


@pytest.mark.parametrize("field", ["stream_owner", "enabled", "grasp_holding", "stall_protected", "fault"])
def test_missing_gripper_evidence_never_means_idle_or_healthy(rig, field):
    _, host, full, status, proof = rig
    del full["telemetry"]["gripper"][field]
    assert not ingest(host, full, status, proof)
    assert not host.snapshot()["gripper/state"]["header"]["valid"]
    assert admission(host, "gripper")["phase"] == "rejected"
