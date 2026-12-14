"""Offline persistence and web integration. No device clients."""
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import pytest

from agx_studio_web.state_v1 import StateAdapter
from agx_task_workflow.task_feed import ReportingDogOps, TaskFeed


@pytest.fixture
def owner(tmp_path):
    ops = ReportingDogOps(Mock(), tmp_path / "jobs.json", backlog=2)
    ops.profiles["p"] = {"name": "private"}
    return ops


def test_query_while_workflow_busy_and_after_overflow(owner):
    ids = [owner.create_job("p")["id"] for _ in range(4)]
    feed = owner.feed
    assert feed.diagnostics() == dict(seq=4, pending=2, dropped=2, errors=0)
    with ThreadPoolExecutor(1) as pool, owner._lock:
        assert pool.submit(feed.status, ids[0]).result(timeout=2)["phase"] == "ready"
    web = StateAdapter(task_status=feed.status)
    events = feed.take()
    assert [event[1]["seq"] for event in events] == [3, 4]
    assert "private" not in repr(events)
    assert all(web.publish(*event) for event in events)
    assert not feed.take()
    assert not owner.bridge.mock_calls


def test_persistence_order_and_failure(owner):
    feed = owner.feed
    key = owner.create_job("p")["id"]
    feed.take()
    with patch.object(owner, "_save", side_effect=OSError):
        with pytest.raises(OSError):
            owner.job_delete(key)
    assert not feed.take()
    assert feed.status(key)["phase"] == "ready"
    assert key in json.loads(owner.path.read_text())["jobs"]
    with patch.object(owner, "_save", side_effect=OSError):
        with pytest.raises(OSError):
            owner.create_job("p")
    assert feed.diagnostics()["seq"] == 1


def test_cancel_delete_restart(owner):
    key = owner.create_job("p")["id"]
    owner.cancel(key)
    assert owner.feed.status(key)["reason"] == "stop_unconfirmed"
    owner.job_delete(key)
    with pytest.raises(KeyError):
        owner.feed.status(key)
    assert owner.feed.take()[-1][2]["reason"] == "deleted"
    key = owner.create_job("p")["id"]
    old = owner.feed.status(key)["header"]["instance"]
    owner.jobs[key]["phase"] = "standing"
    owner._save()
    fresh = ReportingDogOps(Mock(), owner.path)
    assert fresh.job_get(key)["phase"] == "failed"
    with pytest.raises(KeyError):
        fresh.feed.status(key)
    fresh.create_job("p")
    assert fresh.feed.take()[0][1]["instance"] != old
    assert not fresh.bridge.mock_calls


@pytest.mark.parametrize("stage,step,phase", [
    ("done", "confirm_point", "running"), ("failed", "failed", "failed")])
@pytest.mark.parametrize("seen", [False, True])
def test_valve_commit_matches_display(owner, stage, step, phase, seen):
    key = owner.create_job("p")["id"]
    owner.jobs[key].update(phase="valve_running", valve_stage=stage if seen else "working")
    owner.bridge.chassis_state.return_value = dict(
        connected=True, estop=dict(available=True, active=False))
    owner.bridge.point_valve.snapshot.return_value = dict(phase=stage, message="private")
    assert owner.poll(key)["phase"] == step
    assert json.loads(owner.path.read_text())["jobs"][key]["phase"] == step
    event = owner.feed.take()[-1]
    assert event[2]["step"] == step and "private" not in repr(event)
    assert owner.feed.status(key)["phase"] == phase
    owner.bridge.point_valve.snapshot.assert_called_once_with()


def test_observer_fault_is_isolated(owner):
    with patch.object(owner.feed._state, "observe", side_effect=RuntimeError):
        key = owner.create_job("p")["id"]
    assert key in json.loads(owner.path.read_text())["jobs"]
    assert owner.feed.diagnostics()["errors"] == 1
    assert not owner.feed.take()
    assert not owner.bridge.mock_calls
    with pytest.raises(ValueError):
        TaskFeed(backlog=False)

def test_host_opt_in_has_one_owner_and_no_progress_on_read(tmp_path):
    from agx_task_workflow.dog_ops_web import DogOpsWeb
    from agx_task_workflow.dog_ops_workflow import DogOps

    with patch("agx_task_workflow.dog_ops_web.threading.Thread") as thread:
        legacy = DogOpsWeb(Mock(), tmp_path / "original.json", start_worker=False)
        assert type(legacy.ops) is DogOps and legacy.task_feed is None
        host = DogOpsWeb(Mock(), tmp_path / "opt-in.json", start_worker=False,
                         report_tasks=True)
        assert host.task_feed is host.ops.feed
        host.ops.profiles["p"] = {"name": "private"}
        key = host.ops.create_job("p")["id"]
        with patch.object(host.ops, "poll") as poll:
            assert host.task_feed.status(key)["phase"] == "ready"
            assert host.get("jobs/" + key)["phase"] == "ready"
            poll.assert_not_called()
            host.get("jobs/" + key + "/poll")
            poll.assert_called_once_with(key)
        thread.assert_not_called()
