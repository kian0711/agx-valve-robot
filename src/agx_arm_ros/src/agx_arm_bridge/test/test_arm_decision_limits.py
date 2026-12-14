"""Single writer, bounded retention and anti-replay under synthetic saturation."""
from threading import Thread

import pytest

from agx_arm_bridge.arm_decision import ArmDecisionCore
from agx_arm_bridge.offline_feedback import Standstill
from agx_arm_bridge.offline_fixtures import Replay


def test_receipt_eviction_never_reopens_an_identity():
    r = Replay()
    r.sample()
    for seq in range(1, 301):
        a = r.session(seq=seq)
        if seq == 1:
            first = a
        assert a.request("arm/session", op="begin", space="xyz")["phase"] == "accepted"
        sid = r.arm.disconnect(a.key)["stop_id"]
        assert r.stable(sid)["phase"] == "stopped"
    assert r.arm.core.occupancy() == dict(live=0, clients=1, receipts=128, tasks=0,
                                          requests=0, queue=0, events=16, latest=0, samples=0)
    assert a.request("arm/stop", scope="session")["reason"] == "already_stopped"
    assert first.request("arm/stop", scope="session")["reason"] == "obsolete"
    assert first.request("arm/session", op="begin", space="xyz")["reason"] == "obsolete"
    with pytest.raises(ValueError, match="invalid or unarmed"):
        r.session(seq=1)
    assert r.arm.owner is None


def test_single_writer_rejects_reentrant_and_foreign_calls():
    failures = []

    def probe():
        try:
            core.bind("Web", "client", "session", 1, authorized=True)
        except RuntimeError as exc:
            failures.append(str(exc))

    def read():
        probe()
        return 1, None

    core = ArmDecisionCore(read)
    worker = Thread(target=probe)
    worker.start()
    worker.join()
    core.tick()
    assert len(failures) == 2 and core.occupancy()["clients"] == 0
    assert core.bind("Web", "client", "session", 1, authorized=True).seq == 1


def test_live_and_client_limits_preserve_stop_and_high_water_marks():
    core = ArmDecisionCore(lambda: (1, None), live_limit=1, client_limit=1)
    key = core.bind("Web", "c", "s", 1, authorized=True)
    with pytest.raises(ValueError, match="live_bindings_full"):
        core.bind("Web", "c", "s", 2, authorized=True)
    core.disconnect(key)
    with pytest.raises(ValueError, match="client_history_full"):
        core.bind("Web", "other", "s", 1, authorized=True)
    assert core.bind("Web", "c", "s", 2, authorized=True).seq == 2
    assert core.occupancy()["clients"] == core.occupancy()["live"] == 1


def test_task_ledger_saturation_rejects_new_work_but_keeps_lookup_and_cancel():
    r = Replay()
    r.sample()
    core = ArmDecisionCore(lambda: (r.now, r.observation), task_limit=2)

    def task(n):
        return core.bind("Task", "c", "auth", n, authorized=True)

    def move(a, n):
        return core.submit(a, "gripper/move", dict(session=a.session, client=a.client, seq=a.seq,
                                                  received_ns=r.now, task_id=f"t{n}", request_id=f"r{n}",
                                                  width_mm=41, force_n=1))

    a = task(1)
    assert move(a, 1)["phase"] == "accepted"
    core.callback(a, "t1", "running")
    assert core.callback(a, "t1", "succeeded", verified=True)["phase"] == "succeeded"
    b = task(2)
    assert move(b, 2)["phase"] == "accepted"
    stop = core.submit(b, "arm/stop", dict(session=b.session, client=b.client, seq=b.seq, scope="session"))
    assert stop["phase"] == "canceling"
    sid = core.stop.id
    for ms in (20, 100, 100, 120):
        r.advance(ms)
        r.sample(closed_stop_id=sid, closures_ok=True)
        ack = core.tick()
    assert ack["phase"] == "stopped"
    c = task(3)
    for i in range(3, 1003):
        assert move(c, i)["reason"] == "task_history_full"
    assert core.occupancy()["tasks"] == core.occupancy()["requests"] == 2
    assert move(a, 1)["phase"] == "succeeded"
    assert move(b, 2)["phase"] == "stopped"
    assert move(c, 1)["reason"] == "id_conflict"
    assert core.owner is None


def test_queue_flood_and_oversized_packets_cannot_delay_stop():
    r = Replay()
    r.sample()
    a = r.session()
    assert a.request("arm/session", op="begin", space="xyz")["phase"] == "accepted"
    for i in range(1000):
        ack = a.request("arm/session", op="begin", space="xyz", defer=True)
        assert ack["phase"] == ("received" if i < 8 else "rejected")
    assert r.arm.core.occupancy()["queue"] == 8
    assert a.request("arm/stop", scope="session", extra="x" * 101)["phase"] == "canceling"
    assert r.arm.core.occupancy()["queue"] == 0
    assert r.stable(r.arm.stop.id)["phase"] == "stopped"
    b = r.session(seq=8)
    assert b.request("arm/session", op="begin", space="xyz")["phase"] == "accepted"
    ack = b.request("arm/jog", frame=1, axes=[1] * 1000)
    assert (ack["phase"], ack["reason"]) == ("canceling", "packet_too_large")
    assert r.arm.latest() is None


def test_overflow_of_dense_stop_evidence_latches_unknown(monkeypatch):
    monkeypatch.setattr(Standstill, "MAX_SAMPLES", 4)
    r = Replay()
    r.sample()
    a = r.session()
    a.request("arm/session", op="begin", space="xyz")
    sid = r.arm.disconnect(a.key)["stop_id"]
    for _ in range(5):
        r.advance(1)
        ack = r.sample(closed_stop_id=sid, closures_ok=True)
    assert ack["phase"] == "unknown" and ack["reason"] == "stop_evidence_full"
    assert r.stable(sid) is None
    assert r.arm.core.occupancy()["samples"] == 4
    assert r.arm.snapshot()["arm/state"]["stop_unknown"]


def test_authorized_global_stop_survives_full_binding_and_queue_limits():
    r = Replay()
    r.sample()
    a = r.session()
    admin = r.session("Web", allow_all=True)
    a.request("arm/session", op="begin", space="xyz")
    for _ in range(8):
        a.request("arm/session", op="begin", space="xyz", defer=True)
    for i in range(62):
        r.session("Task", client=f"client-{i}")
    with pytest.raises(ValueError, match="live_bindings_full"):
        r.session(seq=8)
    stop = admin.request("arm/stop", scope="all")
    assert stop["phase"] == "canceling"
    assert r.arm.core.occupancy()["queue"] == 0
    assert r.stable(stop["stop_id"])["phase"] == "stopped"
    assert r.arm.core.occupancy()["live"] == 0
    assert admin.request("arm/stop", scope="all")["reason"] == "already_stopped"


def test_ack_and_snapshot_edits_cannot_change_either_history():
    r = Replay()
    r.sample()
    a = r.session()
    a.request("arm/session", op="begin", space="gripper")
    ack = a.request("gripper/velocity", frame=1, original_seq=50, velocity_mm_s=2, lead_mm=1)
    ack["phase"] = "stopped"
    view = r.arm.snapshot()
    assert view["gripper/state"]["event"]["phase"] == "accepted"
    view["gripper/state"]["event"]["frame"] = 99
    view["arm/events"][-1]["event"]["frame"] = 98
    assert r.arm.events()[-1]["event"]["frame"] == 1
    assert r.arm.snapshot()["gripper/state"]["event"]["frame"] == 1
    bad = a.request("gripper/velocity", frame=[2], velocity_mm_s=2, lead_mm=1)
    bad["frame"].append(3)
    assert r.arm.events()[-1]["event"]["frame"] == [2]
    assert r.arm.snapshot()["gripper/state"]["event"]["frame"] == [2]
