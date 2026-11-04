"""Pure safety characterization; no ROS node, SDK, socket or service is used."""

import ast
from pathlib import Path
import pytest
from agx_arm_ctrl.servo_guard import (
    validate_servo_setpoint as setpoint,
    validate_servo_stream_setpoint as stream,
    intersect_position_limits as intersect,
)

NAMES = tuple("joint" + str(i) for i in range(1, 8))
LIMITS = dict.fromkeys(NAMES, (-1.0, 1.0))
ZERO = dict.fromkeys(NAMES, 0.0)
CEILINGS = dict.fromkeys(NAMES, 0.1)


@pytest.fixture(autouse=True, params=["production", "debug"])
def startup_mode(request, monkeypatch):
    """Run every case in both modes with mode readers unavailable."""
    monkeypatch.setenv("AGX_MODE", request.param)
    # Guards must not load mode/configuration, even if the shared reader is absent.
    monkeypatch.setitem(__import__("sys").modules, "agx_studio_common.mode", None)
    monkeypatch.setitem(__import__("sys").modules, "valve_detector.mode", None)


def test_setpoint_returns_limit_order_without_mutation():
    """Verify setpoint returns limit order without mutation."""
    values = [i / 1000 for i in range(7)]
    actual = dict(zip(NAMES, values))
    assert setpoint(NAMES[::-1], values[::-1], [], actual, LIMITS) == values
    assert actual == dict(zip(NAMES, values))
    assert LIMITS == dict.fromkeys(NAMES, (-1.0, 1.0))


@pytest.mark.parametrize(
    "names,positions,velocities",
    [
        (NAMES[:-1], [0.0] * 6, []),
        (NAMES, [0.0] * 6, []),
        ((NAMES[0],) * 7, [0.0] * 7, []),
        (("unknown",) + NAMES[1:], [0.0] * 7, []),
        (NAMES, [0.0] * 7, [0.0] * 6),
    ],
)
def test_bad_dimensions_and_names_rejected(names, positions, velocities):
    """Verify bad dimensions and names rejected."""
    with pytest.raises(ValueError):
        setpoint(names, positions, velocities, ZERO, LIMITS)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), -1.001, 1.001])
def test_invalid_position_rejected(value):
    """Verify invalid position rejected."""
    with pytest.raises(ValueError):
        setpoint(NAMES, [value] + [0.0] * 6, [], ZERO, LIMITS)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.09, 0.09])
def test_invalid_velocity_rejected(value):
    """Verify invalid velocity rejected."""
    with pytest.raises(ValueError):
        setpoint(NAMES, [0.0] * 7, [value] + [0.0] * 6, ZERO, LIMITS)


def test_feedback_leash_and_missing_joint_rejected():
    """Verify feedback leash and missing joint rejected."""
    for actual in [{}, dict.fromkeys(NAMES, 0.020001)]:
        with pytest.raises(ValueError):
            setpoint(NAMES, [0.0] * 7, [], actual, LIMITS)
    assert setpoint(NAMES, [0.02] * 7, [], ZERO, LIMITS) == [0.02] * 7
    assert setpoint(NAMES, [1.0] * 7, [], dict.fromkeys(NAMES, 1.0), LIMITS) == [1.0] * 7


@pytest.mark.parametrize("horizon", [0.0, -0.01, 0.100001, float("nan"), float("inf")])
def test_stream_bad_horizon_rejected(horizon):
    """Verify stream bad horizon rejected."""
    with pytest.raises(ValueError):
        stream(NAMES, [0.0] * 7, [0.0] * 7, ZERO, LIMITS, horizon)


@pytest.mark.parametrize("velocities", [[], [0.0] * 6, [float("nan")] * 7, [0.10001] * 7])
def test_stream_requires_complete_bounded_velocities(velocities):
    """Verify stream requires complete bounded velocities."""
    with pytest.raises(ValueError):
        stream(NAMES, [0.0] * 7, velocities, ZERO, LIMITS, 0.05, velocity_limits=CEILINGS)


@pytest.mark.parametrize(
    "ceilings",
    [
        {"unknown": 0.1},
        dict.fromkeys(NAMES, 0.0),
        dict.fromkeys(NAMES, -0.1),
        dict.fromkeys(NAMES, float("nan")),
        dict.fromkeys(NAMES, float("inf")),
    ],
)
def test_stream_bad_model_ceiling_rejected(ceilings):
    """Verify stream bad model ceiling rejected."""
    with pytest.raises(ValueError):
        stream(NAMES, [0.0] * 7, [0.0] * 7, ZERO, LIMITS, 0.05, velocity_limits=ceilings)


@pytest.mark.parametrize(
    "horizon,expected", [(0.02, 0.0020349065850398866), (0.1, 0.005034906585039887)]
)
def test_first_stream_frame_is_rate_bounded(horizon, expected):
    """Verify first stream frame is rate bounded."""
    out = stream(NAMES, [0.019] * 7, [0.1] * 7, ZERO, LIMITS, horizon, velocity_limits=CEILINGS)
    assert out == pytest.approx([expected] * 7)
    reverse = stream(
        NAMES, [-0.019] * 7, [-0.1] * 7, ZERO, LIMITS, horizon, velocity_limits=CEILINGS
    )
    assert reverse == pytest.approx([-expected] * 7)


def test_stream_previous_command_and_elapsed_cap():
    """Verify stream previous command and elapsed cap."""
    previous = dict.fromkeys(NAMES, 0.005)
    assert stream(
        NAMES, [0.019] * 7, [0.1] * 7, ZERO, LIMITS, 0.05, previous, 0.03, CEILINGS
    ) == pytest.approx([0.009034906585039887] * 7)
    previous = dict.fromkeys(NAMES, -0.019)
    assert stream(
        NAMES, [0.019] * 7, [0.1] * 7, ZERO, LIMITS, 0.05, previous, 10.0, CEILINGS
    ) == pytest.approx([0.00103490658503989] * 7)


@pytest.mark.parametrize(
    "previous,elapsed",
    [({}, 0.01), (ZERO, None), (ZERO, -0.01), (ZERO, float("nan")), (ZERO, float("inf"))],
)
def test_stream_bad_previous_state_rejected(previous, elapsed):
    """Verify stream bad previous state rejected."""
    with pytest.raises(ValueError):
        stream(NAMES, [0.0] * 7, [0.0] * 7, ZERO, LIMITS, 0.05, previous, elapsed, CEILINGS)


def test_stream_keeps_feedback_leash_after_bounding():
    """Verify stream keeps feedback leash after bounding."""
    with pytest.raises(ValueError):
        stream(
            NAMES,
            [0.01] * 7,
            [0.0] * 7,
            ZERO,
            LIMITS,
            0.05,
            dict.fromkeys(NAMES, 0.03),
            0.0,
            CEILINGS,
        )


def test_intersection_uses_tighter_bounds_and_margin():
    """Verify intersection uses tighter bounds and margin."""
    hardware = {"a": (-2.0, 2.0), "b": (-0.5, 0.5)}
    model = {"a": (-1.0, 1.0), "b": (-1.0, 1.0)}
    assert intersect(hardware, model) == {"a": (-0.998, 0.998), "b": (-0.498, 0.498)}
    assert intersect(hardware, model, 0.0) == {"a": (-1.0, 1.0), "b": (-0.5, 0.5)}


@pytest.mark.parametrize(
    "hardware,model,margin",
    [
        ({"a": (-1.0, 1.0)}, {}, 0.002),
        ({"a": (-1.0, 1.0)}, {"a": (-1.0, 1.0)}, -0.001),
        ({"a": (-1.0, 1.0)}, {"a": (-1.0, 1.0)}, float("nan")),
        ({"a": (-float("inf"), 1.0)}, {"a": (-1.0, 1.0)}, 0.002),
        ({"a": (-1.0, 0.0)}, {"a": (0.0, 1.0)}, 0.0),
        ({"a": (0.0, 0.003)}, {"a": (0.0, 0.003)}, 0.002),
    ],
)
def test_invalid_or_empty_intersection_rejected(hardware, model, margin):
    """Verify invalid or empty intersection rejected."""
    with pytest.raises(ValueError):
        intersect(hardware, model, margin)


def test_guards_import_only_pure_standard_library_modules():
    """Verify guards import only pure standard library modules."""
    root = Path(__file__).resolve().parents[1] / "agx_arm_ctrl"
    for name in ["servo_guard.py", "teach_guard.py"]:
        tree = ast.parse((root / name).read_bytes())
        imported = {
            item.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for item in node.names
        }
        assert imported <= {"math", "time"}
        assert not any(isinstance(node, ast.ImportFrom) for node in ast.walk(tree))
