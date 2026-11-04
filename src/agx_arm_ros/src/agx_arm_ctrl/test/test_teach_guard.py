"""Read-only teach-exit checks with a simulated clock and feedback source."""

from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from agx_arm_ctrl.teach_guard import check_leader_still


@pytest.fixture(autouse=True, params=["production", "debug"])
def startup_mode(request, monkeypatch):
    """Run every case in both modes with mode readers unavailable."""
    monkeypatch.setenv("AGX_MODE", request.param)
    monkeypatch.setitem(__import__("sys").modules, "agx_studio_common.mode", None)
    monkeypatch.setitem(__import__("sys").modules, "valve_detector.mode", None)


class Clock:
    """Simulated time source that never sleeps in real time."""

    def __init__(self):
        """Start the simulated feedback timeline."""
        self.now = 100.0
        self.sleeps = []

    def read(self):
        """Return the simulated time."""
        return self.now

    def sleep(self, seconds):
        """Advance simulated time without blocking."""
        self.sleeps.append(seconds)
        self.now += seconds


def leader(clock, *, hz=10.0, age=0.0, values=None, frozen=False):
    """Expose only the two read-only feedback methods."""
    arm = Mock(spec_set=["get_leader_joint_angles", "get_arm_status"])
    arm.get_leader_joint_angles.side_effect = lambda: NS(
        hz=hz,
        timestamp=(100.0 if frozen else clock.now) - age,
        msg=[0.0] * 7 if values is None else values(),
    )
    arm.get_arm_status.return_value = NS(
        hz=10.0,
        msg=NS(
            arm_status=0, motion_status=0, err_status=0, communication_status_joint=[False] * 7
        ),
    )
    return arm


def test_stationary_exit_needs_fresh_continuous_feedback():
    """Verify stationary exit needs fresh continuous feedback."""
    clock = Clock()
    arm = leader(clock)
    check_leader_still(arm, 7, clock=clock.read, sleep=clock.sleep)
    assert 0.35 <= clock.now - 100.0 < 0.4
    assert all(value == 0.03 for value in clock.sleeps)
    assert arm.get_leader_joint_angles.call_count >= 12
    assert arm.get_arm_status.call_count == arm.get_leader_joint_angles.call_count
    assert {call[0] for call in arm.mock_calls} == {"get_leader_joint_angles", "get_arm_status"}


@pytest.mark.parametrize("hz,age", [(9.9, 0.0), (10.0, 0.500001), (10.0, -0.001)])
def test_bad_feedback_rate_or_age_rejected(hz, age):
    """Verify bad feedback rate or age rejected."""
    clock = Clock()
    with pytest.raises(ValueError, match="反馈缺失或过期"):
        check_leader_still(leader(clock, hz=hz, age=age), 7, clock=clock.read, sleep=clock.sleep)
    assert clock.sleeps == []


def test_missing_feedback_rejected():
    """Verify missing feedback rejected."""
    clock = Clock()
    arm = leader(clock)
    arm.get_leader_joint_angles.side_effect = None
    arm.get_leader_joint_angles.return_value = None
    with pytest.raises(ValueError):
        check_leader_still(arm, 7, clock=clock.read, sleep=clock.sleep)


@pytest.mark.parametrize("values", [[0.0] * 6, [float("nan")] * 7, [float("inf")] * 7])
def test_bad_joint_feedback_rejected(values):
    """Verify bad joint feedback rejected."""
    clock = Clock()
    with pytest.raises(ValueError, match="反馈不完整"):
        check_leader_still(
            leader(clock, values=lambda: values), 7, clock=clock.read, sleep=clock.sleep
        )


@pytest.mark.parametrize(
    "fault", ["missing", "rate", "arm_status", "motion_status", "err_status", "communication"]
)
def test_abnormal_arm_status_rejected(fault):
    """Verify abnormal arm status rejected."""
    clock = Clock()
    arm = leader(clock)
    status = arm.get_arm_status.return_value
    if fault == "missing":
        arm.get_arm_status.return_value = None
    elif fault == "rate":
        status.hz = 9.9
    elif fault == "communication":
        status.msg.communication_status_joint[3] = True
    else:
        setattr(status.msg, fault, 1)
    with pytest.raises(ValueError, match="状态异常"):
        check_leader_still(arm, 7, clock=clock.read, sleep=clock.sleep)
    assert clock.sleeps == []


@pytest.mark.parametrize("movement", ["displacement", "velocity", "drift"])
def test_moving_leader_cannot_exit_teach(movement):
    """Verify moving leader cannot exit teach."""
    clock = Clock()
    frames = [0]

    def values():
        """Produce deterministic moving joint feedback."""
        index = frames[0]
        frames[0] += 1
        if movement == "displacement":
            value = 0.0 if index == 0 else 0.003
        elif movement == "velocity":
            value = 0.0 if index == 0 else 0.0016
        else:
            value = index * 0.0002
        return [value] + [0.0] * 6

    arm = leader(clock, values=values)
    with pytest.raises(ValueError, match="停稳机械臂"):
        check_leader_still(arm, 7, clock=clock.read, sleep=clock.sleep)
    assert clock.now - 100.0 < 0.4


def test_frozen_timestamps_cannot_be_mistaken_for_stillness():
    """Verify frozen timestamps cannot be mistaken for stillness."""
    clock = Clock()
    with pytest.raises(ValueError, match="未持续更新"):
        check_leader_still(leader(clock, frozen=True), 7, clock=clock.read, sleep=clock.sleep)
