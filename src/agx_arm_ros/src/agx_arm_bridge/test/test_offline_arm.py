"""Arm v1 contract replay. No ROS graph, services, device or system time."""
from dataclasses import replace
import json
from pathlib import Path

import pytest

from agx_arm_bridge.offline_arm import ACTIONS, FRAMES, SimArm
from agx_arm_bridge.offline_fixtures import Replay, read_fixture


@pytest.fixture
def rig():
    replay = Replay()
    replay.sample()
    return replay


def begin(a, space="xyz", **options):
    return a.request("arm/session", op="begin", space=space, **options)


def jog(a, frame=1, axes=(.25, 0, 0), space="xyz"):
    return a.request("arm/jog", frame=frame, axes=axes, space=space,
                     speed_mm_s=5, speed_deg_s=3)


def active(rig):
    a = rig.session()
    assert begin(a)["phase"] == "accepted"
    assert rig.arm.snapshot()["arm/state"]["session_state"] == "starting"
    assert jog(a)["phase"] == "running"
    return a


def test_manifest_and_serializable_read_fixture():
    root = Path(__file__).resolve().parents[5]
    manifest = json.loads((root / "docs/interfaces.v1.json").read_text())
    owned = {i["path"] for i in manifest["interfaces"] if i["owner"] == "Arm"}
    view = read_fixture()
    assert owned == (set(view) - {"legacy_jog"}) | FRAMES | ACTIONS | {"arm/session", "arm/stop"}
    assert json.loads(json.dumps(view, allow_nan=False))["arm/state"]["header"]["observed_ns"] == 10**9
    assert view["legacy_jog"]["jog_ready"] is True


def test_unavailable_sources_and_unarmed_handset():
    r = Replay()
    assert begin(r.session())["phase"] == "rejected"
    with pytest.raises(ValueError):
        r.session(seq=8, centered=False)
    with pytest.raises(ValueError):
        r.arm.bind("Web", "c", "s", 1, authorized=False)
    arm = SimArm(lambda: 0, lambda: 1 / 0)
    assert not arm.snapshot()["arm/state"]["ready"]


@pytest.mark.parametrize("evidence", [
    dict(chassis_clear=None), dict(supervised=None), dict(supervised=False),
    dict(guard_ns=None), dict(guard_ns=800_000_000), dict(mode=None),
    dict(legacy_ok=False), dict(boot_ready=None), dict(comm_fault=True),
    dict(arm_status=2), dict(error=7), dict(velocity=(.2,) * 7),
    dict(joints_ns=200_000_000), dict(status_ns=None), dict(tcp_ns=10**9+1),
    dict(position=(0,) * 6), dict(xyzw=(0, 0, 0, 0)), dict(mode=True),
])
def test_packet_cannot_override_gates(rig, evidence):
    rig.sample(**evidence)
    a = rig.session()
    ack = begin(a, legacy_ok=True, chassis_clear=True, supervised=True)
    assert ack["phase"] == "rejected"
    assert rig.arm.owner is None


def test_projections_are_detached_and_age_without_polling_effects(rig):
    a = active(rig)
    rig.advance(50)
    view = rig.arm.snapshot()
    assert view["arm/feedback"]["header"]["age_ms"] == 50
    assert not view["legacy_jog"]["jog_ready"]
    assert view["legacy_jog"]["jog_session"] == {
        "client": a.key.client, "seq": 7, "space": "xyz", "state": "active"}
    view["arm/state"]["owner"]["seq"] = 100
    view["arm/events"].clear()
    assert rig.arm.snapshot()["arm/state"]["owner"]["seq"] == 7
    assert len(rig.arm.events()) == 2
    rig.advance(751)
    stale = rig.arm.snapshot()
    assert not stale["arm/feedback"]["header"]["valid"]
    assert not stale["arm/state"]["mode_fresh"]
    assert not stale["legacy_jog"]["telemetry"]["fresh"]
    assert rig.arm.tick()["phase"] == "canceling"


def test_fault_and_gripper_fidelity(rig):
    active(rig)
    result = rig.sample(error=47, arm_status=3, mode=2, gripper_enabled=False,
                        gripper_fault=True, stall_protected=True, stream_owner="knob", holding=True)
    assert result["phase"] == "canceling"
    view = rig.arm.snapshot()
    state, grip = view["arm/state"], view["gripper/state"]
    assert (state["error"], state["arm_status"], state["mode"]) == (47, 3, "2")
    assert grip["stream_owner"] == "knob" and grip["grasp_holding"]
    assert not grip["enabled"] and grip["fault"] and grip["stall_protected"]


@pytest.mark.parametrize("field,value", [("client", "other"), ("session", "other"),
                                         ("seq", 8), ("instance", "old")])
def test_binding_and_conflict(rig, field, value):
    a = active(rig)
    p = a.packet(scope="session")
    p[field] = value
    assert rig.arm.submit(a.key, "arm/stop", p)["phase"] == "rejected"
    assert rig.arm.submit(replace(a.key), "arm/stop", a.packet(scope="session"))["phase"] == "rejected"
    assert begin(rig.session("Web"))["reason"] == "conflict"
    assert rig.arm.owner is a.key
    assert jog(a, 2)["phase"] == "running"


def test_release_fences_queue_and_retries(rig):
    a = active(rig)
    for _ in range(rig.arm.capacity):
        assert begin(a, defer=True)["phase"] == "received"
    assert begin(a, defer=True)["reason"] == "full"
    stop = a.request("arm/session", op="release", space="xyz")
    assert stop["phase"] == "canceling"
    assert rig.arm.pump_one() is None
    assert jog(a, 2)["phase"] == "rejected"
    assert begin(rig.session("Web"))["reason"] == "stop_pending"
    assert a.request("arm/stop", scope="session")["stop_id"] == stop["stop_id"]
    result = rig.stable(stop["stop_id"])
    assert result["phase"] == "stopped"
    assert a.request("arm/stop", scope="session")["stop_id"] == stop["stop_id"]
    assert jog(a, 3)["phase"] == "rejected"
    assert begin(rig.session("Web", seq=8))["phase"] == "accepted"


def test_deferred_begin_expiry_release_and_safety_recheck(rig):
    a = rig.session()
    begin(a, defer=True)
    rig.advance(151)
    assert rig.arm.pump_one()["reason"] == "expired"
    begin(a, defer=True)
    a.request("arm/session", op="release", space="xyz")
    assert rig.arm.pump_one() is None and rig.arm.owner is None
    begin(rig.session(seq=8), defer=True)
    rig.sample(supervised=None)
    assert rig.arm.pump_one()["phase"] == "rejected"


def test_only_privileged_global_stop_cancels_foreign_owner(rig):
    active(rig)
    b = rig.session("Web")
    assert b.request("arm/stop", scope="all", allow_all=True)["reason"] == "forbidden"
    admin = rig.session("Task", allow_all=True)
    ack = admin.request("arm/stop", scope="all")
    assert ack["phase"] == "canceling"
    assert admin.request("arm/stop", scope="all")["phase"] == "canceling"
    assert rig.stable(ack["stop_id"])["phase"] == "stopped"


@pytest.mark.parametrize("frame,axes,space", [
    (2, (1, 0, 0), "xyz"), (1, (1, 0, 0), "xyz"), (3, (.1, 0, 0), "rpy"),
    (3, (float("nan"), 0, 0), "xyz"), (3, (2, 0, 0), "xyz"), (True, (0, 1, 0), "xyz")])
def test_bad_frames_stop_active_joystick(rig, frame, axes, space):
    a = active(rig)
    assert jog(a, 2)["phase"] == "running"
    assert jog(a, frame, axes, space)["phase"] == "canceling"
    assert rig.arm.snapshot()["arm/state"]["stop_pending"]


def test_g11_vector_renewal_neutral_and_restart(rig):
    a = rig.session()
    p = dict(client=a.key.client, seq=7, cmd="jog_start", joystick_space="xyz",
             joystick_frame=1, joystick_axes=[.25, 0, 0], speed_mm_s=5, speed_deg_s=3,
             release_protocol=3, transport="http_hold")
    assert a.legacy(p, http=True)["frame"] == 1
    assert a.legacy(dict(p, cmd="jog_heartbeat", joystick_frame=2,
                         joystick_axes=[0, 0, 0]), http=True)["phase"] == "running"
    assert a.request("arm/heartbeat", frame=3)["phase"] == "rejected"
    stamp = rig.arm.disconnect(a.key)["stop_id"]
    assert rig.stable(stamp)["phase"] == "stopped"
    with pytest.raises(ValueError):
        rig.session(seq=8, centered=False)
    b = rig.session(seq=8)
    assert begin(b)["phase"] == "accepted"
    assert jog(a, 4)["phase"] == "rejected"
    assert jog(b, axes=(0, 0, 0))["phase"] == "rejected"
    restarted = Replay()
    restarted.sample()
    c = restarted.session(seq=8)
    assert restarted.arm.submit(b.key, "arm/session", b.packet(op="begin", space="xyz"))["phase"] == "rejected"
    assert restarted.arm.submit(c.key, "arm/session", b.packet(op="begin", space="xyz"))["phase"] == "rejected"


@pytest.mark.parametrize("cmd", ["joint_start", "jog_start"])
def test_web_release_protocol_heartbeat_and_disconnect(rig, cmd):
    a = rig.session("Web", fixed_button=cmd == "jog_start")
    p = dict(client=a.key.client, seq=7, cmd=cmd, joint="joint1", axis=0, direction=1,
             speed_mm_s=5, speed_deg_s=3, transport="http_hold")
    with pytest.raises(ValueError):
        a.legacy(p, http=True)
    p.update(release_protocol=3)
    assert a.legacy(p, http=True)["phase"] == "running"
    assert a.legacy(dict(p, cmd="jog_heartbeat"), http=True)["frame"] == 2
    assert a.legacy(dict(p, cmd="jog_stop"))["phase"] == "canceling"


def test_heartbeat_never_starts_and_loss_never_renews(rig):
    a = rig.session("Web")
    begin(a, "joint")
    assert a.request("arm/heartbeat", frame=1)["phase"] == "rejected"
    rig.advance(601)
    assert rig.sample()["reason"] == "lease_expired"


@pytest.mark.parametrize("skew", [-151, 1])
def test_queued_old_or_future_frame_rejected(rig, skew):
    a = active(rig)
    p = a.packet(frame=2, space="xyz", axes=[.25, 0, 0], speed_mm_s=5, speed_deg_s=3)
    p["received_ns"] += skew * 10**6
    assert rig.arm.submit(a.key, "arm/jog", p)["phase"] == "canceling"


@pytest.mark.parametrize("slow", [False, True])
def test_standstill_requires_distinct_samples_and_matching_receipt(rig, slow):
    a = active(rig)
    stop = a.request("arm/stop", scope="session")["stop_id"]
    rig.advance(1)
    for _ in range(20):
        assert rig.sample(closed_stop_id=stop, closures_ok=True) is None
    assert len(rig.arm.stop.samples) == 1
    assert rig.sample(closed_stop_id="other", closures_ok=True) is None
    assert len(rig.arm.stop.samples) == 0
    assert rig.stable(stop, slow=slow)["phase"] == "stopped"


def test_missing_receipt_timeout_latches_unknown(rig):
    a = active(rig)
    stop = a.request("arm/stop", scope="session")["stop_id"]
    rig.advance(1501)
    assert rig.sample()["phase"] == "unknown"
    assert rig.stable(stop) is None
    assert rig.arm.snapshot()["arm/state"]["stop_unknown"]
    assert begin(rig.session("Web"))["phase"] == "rejected"


@pytest.mark.parametrize("field", ["servo_active", "controller_active", "comm_fault"])
def test_activity_or_fault_prevents_confirmation(rig, field):
    a = active(rig)
    sid = rig.arm.disconnect(a.key)["stop_id"]
    for _ in range(12):
        rig.advance(100)
        assert rig.sample(closed_stop_id=sid, closures_ok=True, **{field: True}) is None
    assert rig.arm.stop


def test_knob_correlates_legacy_events_and_keeps_measured_hold(rig):
    a = rig.session()
    begin(a, "gripper")
    for seq, v in [(1001, 2), (1002, 1), (1003, 0)]:
        rig.advance(50)
        rig.sample(stream_owner=a.key.client, holding=True)
        ack = a.legacy(dict(cmd="gripper_velocity", client=a.key.client, seq=seq,
                            velocity_mm_s=v, lead_mm=1))
        assert (ack["seq"], ack["frame"], ack["original_seq"]) == (7, seq-1000, seq)
        view = rig.arm.snapshot()["gripper/state"]
        assert view["event"] == ack and view["grasp_holding"]
    assert ack["phase"] == "canceling"
    assert rig.stable(ack["stop_id"])["original_seq"] == 1003


def test_grip_unknown_and_expiry(rig):
    rig.sample(gripper_enabled=None)
    assert begin(rig.session(), "gripper")["phase"] == "rejected"
    rig.sample()
    a = rig.session(seq=8)
    begin(a, "gripper")
    a.request("gripper/velocity", velocity_mm_s=2, lead_mm=1, frame=1)
    rig.advance(350)
    assert rig.sample()["reason"] == "lease_expired"


@pytest.mark.parametrize("path,goal", [
    ("arm/move_to_pose", dict(target=dict(frame_id="base_link", position_m=[.3, 0, .2],
                                          orientation_xyzw=[0, 0, 0, 1]), speed_mm_s=5, speed_deg_s=3)),
    ("gripper/move", dict(width_mm=42, force_n=.5))])
def test_action_dedup_late_callback_and_single_terminal(rig, path, goal):
    a = rig.session("Task")
    p = dict(goal, task_id="job", request_id="req")
    assert a.request(path, **p)["phase"] == "accepted"
    assert rig.arm.callback(a.key, "job", "running")["phase"] == "running"
    assert a.request(path, **p)["reason"] == "lookup"
    assert a.request(path, **dict(p, task_id="other"))["reason"] == "id_conflict"
    sid = a.request("arm/stop", scope="session")["stop_id"]
    assert rig.arm.callback(a.key, "job", "succeeded", verified=True) is None
    assert rig.stable(sid)["phase"] == "stopped"
    assert a.request(path, **p)["phase"] == "stopped"
    assert rig.arm.callback(a.key, "job", "succeeded", verified=True) is None
    assert rig.arm.task_status("job")["phase"] == "stopped"


def test_event_sequence_is_independent_of_reads_and_latest_is_detached(rig):
    a = active(rig)
    for frame in range(2, 23):
        rig.advance(50)  # virtual 20 Hz only
        rig.sample()
        assert jog(a, frame, (1, 1, 0))["frame"] == frame
        rig.arm.snapshot()
    events = rig.arm.events()
    assert len(events) == 16
    assert [e["header"]["seq"] for e in events] == list(range(8, 24))
    latest = rig.arm.latest()
    assert sum(x*x for x in latest["axes"]) == pytest.approx(1)
    latest["frame"] = 0
    assert rig.arm.latest()["frame"] == 22
    rig.arm.disconnect(a.key)
    assert rig.arm.latest() is None


def test_stale_gripper_packet_rejected(rig):
    a = rig.session()
    begin(a, "gripper")
    p = a.packet(velocity_mm_s=2., frame=1, lead_mm=1.)
    rig.advance(251)
    rig.sample()
    assert rig.arm.submit(a.key, "gripper/velocity", p)["phase"] == "canceling"
    assert rig.arm.latest() is None


def test_failed_or_stale_stop_evidence_cannot_pass(rig):
    a = active(rig)
    sid = rig.arm.disconnect(a.key)["stop_id"]
    for delta in range(12):
        rig.advance(100)
        assert rig.sample(closed_stop_id=sid, closures_ok=delta > 1,
                          position=(.002 * (delta % 2),) * 7) is None
    rig.advance(100)
    assert rig.sample(closed_stop_id=sid, closures_ok=True, status_ns=rig.now-200_000_000) is None
    assert not rig.arm.stop.samples


def test_loss_of_supervision_drops_pending_input(rig):
    a = active(rig)
    rig.advance(50)
    assert rig.sample(supervised=None)["phase"] == "canceling"
    assert rig.arm.latest() is None
    assert jog(a, 2)["phase"] == "rejected"


def test_task_success_requires_explicit_verification(rig):
    task = rig.session("Task")
    result = task.request("gripper/move", task_id="t", request_id="r", width_mm=42, force_n=.5)
    assert result["phase"] == "accepted"
    rig.arm.callback(task.key, "t", "running")
    assert rig.arm.callback(task.key, "t", "succeeded") is None
    assert rig.arm.callback(task.key, "t", "succeeded", verified=True)["phase"] == "succeeded"
    assert rig.arm.callback(task.key, "t", "failed") is None
    assert rig.arm.owner is None


@pytest.mark.parametrize("cause", ["failure", "timeout"])
def test_action_failure_waits_for_evidence_and_never_retries(rig, cause):
    a = rig.session("Task")
    p = dict(task_id="job", request_id="req", width_mm=42, force_n=.5)
    a.request("gripper/move", **p)
    if cause == "timeout":
        rig.advance(15000)
        outcome = rig.sample()
    else:
        outcome = rig.arm.callback(a.key, "job", "failed")
    assert outcome["phase"] == "canceling"
    assert rig.stable(outcome["stop_id"])["phase"] == "failed"
    assert a.request("gripper/move", **p)["phase"] == "failed"
    assert rig.arm.owner is None


def test_invalid_legacy_knob_sequence_and_competing_stream(rig):
    a = rig.session()
    rig.sample(gripper_busy=True, stream_owner="other")
    assert begin(a, "gripper")["phase"] == "rejected"
    rig.sample()
    b = rig.session(seq=8)
    begin(b, "gripper")
    p = dict(cmd="gripper_velocity", client=b.key.client, seq=99, velocity_mm_s=1, lead_mm=1)
    assert b.legacy(p)["phase"] == "accepted"
    assert b.legacy(p)["phase"] == "canceling"


def test_display_records_have_required_ack_and_clocks(rig):
    from agx_arm_bridge.offline_fixtures import display_records
    for stage in ("idle", "running"):
        if stage == "running":
            active(rig)
        rows = list(display_records(rig.arm.snapshot()))
        assert len(rows) == (3 if stage == "idle" else 5)
        for path, header, data in rows:
            assert header["observed_ns"] == rig.now and header["valid"]
            if path in ("gripper/state", "arm/events"):
                assert {"session", "client", "seq", "phase", "reason"} <= data["event"].keys()


def test_ack_is_not_applied_gripper_frame_or_hold(rig):
    a = rig.session()
    begin(a, "gripper")
    msg = dict(cmd="gripper_velocity", client=a.key.client, seq=1001, velocity_mm_s=2, lead_mm=1)
    ack = a.legacy(msg)
    assert ack["frame_result"] == "unknown" and ack["phase"] == "accepted"
    confirm = rig.arm.confirm_grip
    assert confirm(a.key, 1, "streaming", rig.now) is None
    rig.sample(stream_owner=a.key.client, gripper_busy=True)
    enabling = confirm(a.key, 1, "enabling", rig.now)
    assert enabling["phase"] == "accepted" and enabling["frame_result"] == "enabling"
    assert confirm(a.key, 1, "streaming", rig.now) is None
    rig.advance(20)
    rig.sample(stream_owner=a.key.client, gripper_busy=True)
    evidence = confirm(a.key, 1, "streaming", rig.now)
    assert (evidence["seq"], evidence["frame"], evidence["original_seq"]) == (7, 1, 1001)
    assert evidence["phase"] == "running" and not evidence["grasp_holding"]
    assert confirm(a.key, 1, "streaming", rig.now) is None
    a.legacy(dict(msg, seq=1002))
    assert confirm(a.key, 1, "holding", rig.now) is None
    assert confirm(a.key, 2, "holding", rig.now) is None
    rig.advance(20)
    rig.sample(stream_owner=a.key.client, holding=True)
    hold = confirm(a.key, 2, "holding", rig.now)
    assert hold["frame_result"] == "holding" and hold["grasp_holding"]
    assert hold["phase"] != "stopped"
    rig.arm.disconnect(a.key)
    assert confirm(a.key, 2, "streaming", rig.now) is None


@pytest.mark.parametrize("guard", ["arm_holding", "teach_active", "teach_pending", "arm_busy",
                                   "saved_pose_active", "stall_protected", "holding"])
def test_unknown_knob_interlocks_fail_closed(rig, guard):
    rig.sample(**{guard: None})
    assert begin(rig.session(), "gripper")["phase"] == "rejected"


def test_standstill_cannot_bridge_an_unobserved_gap(rig):
    sid = rig.arm.disconnect(active(rig).key)["stop_id"]
    for dt in (10, 30, 240, 50):
        rig.advance(dt)
        assert rig.sample(closed_stop_id=sid, closures_ok=True) is None
    assert rig.arm.stop is not None
