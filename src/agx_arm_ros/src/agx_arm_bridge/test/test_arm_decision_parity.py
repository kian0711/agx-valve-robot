"""Deterministic decision comparison and optional offline timing probe."""
import hashlib
import json
from math import ceil
import os
from time import perf_counter_ns, thread_time_ns

import pytest

from agx_arm_bridge.offline_fixtures import Replay


def begin(a, space="xyz", **options):
    return a.request("arm/session", op="begin", space=space, **options)


def jog(a, frame):
    return a.request("arm/jog", frame=frame, axes=(.25, 0, 0), space="xyz",
                     speed_mm_s=5, speed_deg_s=3)


def grip(a, frame):
    return a.request("gripper/velocity", frame=frame, original_seq=700 + frame,
                     velocity_mm_s=2, lead_mm=1)


def goal(a, task="job", width=41):
    return a.request("gripper/move", task_id=task, request_id="req-" + task,
                     width_mm=width, force_n=1)


def steps(r, case):
    a = r.session("Task" if case.startswith("task") else "G11")
    if case == "absent":
        yield begin(a)
        return
    r.sample()
    if case == "refusals":
        for n, patch in enumerate((dict(guard_ns=None), dict(chassis_clear=False),
                                   dict(supervised=None), dict(legacy_ok=False), dict(mode=2),
                                   dict(status_ns=0), dict(gripper_enabled=None),
                                   dict(gripper_fault=True), dict(stream_owner="other"),
                                   dict(arm_busy=True)), 8):
            r.sample(**patch)
            yield begin(r.session(seq=n), "gripper", legacy_ok=True, supervised=True)
        return
    if case.startswith("task"):
        yield goal(a)
        yield goal(a)
        yield goal(a, width=42)
        yield r.arm.callback(a.key, "job", "running")
        if case == "task_timeout":
            r.advance(15000)
            yield r.sample()
        else:
            yield a.request("arm/stop", scope="session")
        yield r.arm.callback(a.key, "job", "succeeded", verified=True)
        yield r.stable(r.arm.stop.id)
        yield goal(a)
        yield r.arm.task_status("job")
        return
    if case == "queue":
        for _ in range(r.arm.capacity + 1):
            yield begin(a, defer=True)
        r.advance(151)
        r.sample()
        yield r.arm.pump_one()
        yield a.request("arm/stop", scope="session")
        yield r.arm.pump_one()
        yield begin(a)
        return
    if case == "grip":
        yield begin(a, "gripper")
        for i, result in enumerate(("enabling", "streaming", "holding"), 1):
            yield grip(a, i)
            r.advance(50)
            yield r.sample(stream_owner=a.key.client, gripper_busy=i != 3, holding=i == 3)
            yield r.arm.confirm_grip(a.key, i - 1, "streaming", r.now)
            yield r.arm.confirm_grip(a.key, i, result, r.now)
        yield r.arm.disconnect(a.key)
        yield r.stable(r.arm.stop.id)
        return
    yield begin(a)
    yield jog(a, 1)
    r.advance(50)
    yield r.sample()
    yield jog(a, 2)
    if case == "conflict":
        yield begin(r.session("Web"))
        yield r.session("Web", seq=8).request("arm/stop", scope="all")
        yield r.session("Web", seq=9, allow_all=True).request("arm/stop", scope="all")
    elif case == "reorder":
        yield jog(a, 1)
    elif case == "disconnect":
        yield r.arm.disconnect(a.key)
    elif case == "stale":
        r.advance(200)
        yield r.arm.tick()
    elif case == "lease":
        r.advance(600)
        yield r.sample()
    elif case == "loss":
        yield r.sample(supervised=None)
    else:
        yield a.request("arm/session", op="release", space="xyz")
    sid = r.arm.stop.id
    yield jog(a, 3)
    r.advance(20)
    yield r.sample(closed_stop_id="wrong", closures_ok=True)
    if case == "unknown":
        r.advance(1500)
        yield r.sample()
    yield r.stable(sid, slow=case == "slow")
    yield a.request("arm/stop", scope="session")
    yield begin(r.session(seq=10))


def trace(case):
    r = Replay()
    rows = []
    for reply in steps(r, case):
        rows.append([reply, r.arm.latest(), r.arm.snapshot()])
    # The only nondeterministic datum is the UUID, including its stop ID prefix.
    return json.dumps(rows, sort_keys=True, allow_nan=False, separators=(",", ":")).replace(
        r.arm.instance, "INSTANCE")


CASES = ("absent", "refusals", "task_timeout", "task_cancel", "queue", "grip",
         "conflict", "reorder", "disconnect", "stale", "lease", "loss", "unknown", "slow", "release")


def timing(kind, count=3000):
    """Include local envelope creation through synchronous decision, exclude fixture refresh."""
    r = Replay()
    r.sample()
    a = r.session()
    if kind != "full":
        assert begin(a, "gripper" if kind == "grip" else "xyz")["phase"] == "accepted"
    else:
        for _ in range(r.arm.capacity):
            assert begin(a, defer=True)["phase"] == "received"
    timings = {"cpu": [], "wall": []}
    for i in range(1, count + 101):
        r.advance(50)
        r.sample()
        t0 = perf_counter_ns()
        cpu = thread_time_ns()
        if kind == "grip":
            ack = grip(a, i)
        elif kind == "full":
            ack = begin(a, defer=True)
        else:
            ack = jog(a, i)
        used = thread_time_ns() - cpu
        wall = perf_counter_ns() - t0
        assert (ack["phase"], ack["reason"]) == {
            "grip": ("accepted", "awaiting_frame_evidence"),
            "jog": ("running", ""), "full": ("rejected", "full")}[kind]
        if i > 100:
            timings["cpu"].append(used)
            timings["wall"].append(wall)
    result = {}
    for clock, samples in timings.items():
        samples.sort()
        result[clock] = [round(sum(samples) / count / 1000, 2)] + [
            round(samples[ceil(count * q / 100) - 1] / 1000, 2) for q in (50, 95, 99)]
    return result



# SHA-256 over canonical JSON from the unmodified d7e12bb SimArm and feedback.
# Each step includes the reply, latest input and entire snapshot with event history.
EXPECTED = {
    "absent": "f764f06c928a3ef7225f75bd106ead619c6d945557667e8af7f06d5eddaf2f93",
    "refusals": "d219bd59d85e5037fc0b428f53962b328a6f15b7d6d135d335028455c8bf3854",
    "task_timeout": "b6ae3605de181d35115587b368ce417ddb72e0e52cb45c26bf4eee446d91a7d7",
    "task_cancel": "006730b5406ca7b70dd015c56e0d6e07be7089c34d76aae98927e454c89bc7af",
    "queue": "98fda966a22d82884b77cf359552fd2e03a8877b0c02cb7fca42363bafd1036b",
    "grip": "ae1c6fe1643fc9f3218f6d458ebfd38a76be531ac5ac0d033e0f3d48f1922da1",
    "conflict": "9a1c6fa3e1c2746b0afcf58c436aca6aea84de5597295365ef05339c60c12df2",
    "reorder": "c867119d8c0abd072fe5a0ab913c7cb957ec4e9abca92d768503e872d2b192e6",
    "disconnect": "6691827ac71def484ab3ae3dc3d20da0c4f8a443f65fc78577c3856db0d0c7f0",
    "stale": "9a3dd022b4b547cf91e27b5ba108385009b5b3c1a7b9e7441591f18e20389835",
    "lease": "f6f81b0048e5e3d1d2e9fa38853184077bed8b324af5fd2cd43232b93f23af23",
    "loss": "f670b5f13cb86bd165fdba6644468f8233b7eba0c1a119ca16889286cf58483f",
    "unknown": "5bd01d59e539946abff7e58c81eb8c2bce07a62a3248d54486d4c5b5d7261e82",
    "slow": "0d4bd4396be43c179542d4eb6ebb9411f9898eededa799ab610f0ff5112c971c",
    "release": "3e61db53a37822a010fa18352e4ef55cc146dc1775548c71ade36f4abc6a8179",
}


@pytest.mark.parametrize("case", CASES)
def test_same_decisions_as_d7e12bb(case):
    assert hashlib.sha256(trace(case).encode()).hexdigest() == EXPECTED[case]


def test_decision_timing(capsys):
    """Set ARM_OFFLINE_TIMING=1 with pytest -s for 3000 samples per path."""
    report = os.environ.get("ARM_OFFLINE_TIMING") == "1"
    for kind in ("jog", "grip", "full"):
        data = timing(kind, 3000 if report else 10)
        for mean, p50, p95, p99 in data.values():
            assert mean >= 0 and 0 <= p50 <= p95 <= p99
        if report:
            with capsys.disabled():
                print(kind, "mean/p50/p95/p99 us", data)
