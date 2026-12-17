"""Offline ROS Humble tests. Build parameters only, without starting any nodes."""
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

launch = pytest.importorskip("launch")
pytest.importorskip("moveit_configs_utils")
ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "src/agx_arm_ros/src/agx_arm_moveit/launch/_moveit_config_builder.py"
spec = importlib.util.spec_from_file_location("boot_builder", BUILDER)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def context(seed):
    ctx = launch.LaunchContext()
    ctx.launch_configurations.update(
        arm_type="nero", effector_type="agx_gripper", revo2_type="left",
        tcp_offset="[0,0,0,0,0,0]", initial_positions_file=str(seed))
    return ctx


def write_seed(path, joint7):
    positions = dict.fromkeys([f"joint{i}" for i in range(1, 8)], 0.0)
    positions.update(gripper=0.0, joint7=joint7)
    path.write_text(yaml.safe_dump({"initial_positions": positions}))


def test_same_measured_launch_builds_once_with_isolated_parameters(tmp_path, monkeypatch):
    seed = tmp_path / "seed.yaml"
    write_seed(seed, 0.1)
    monkeypatch.delenv("AGX_SYSTEMD_MANAGED", raising=False)
    expected = builder.build_moveit_config(context(seed))
    monkeypatch.setenv("AGX_SYSTEMD_MANAGED", "1")
    ctx = context(seed)
    with patch.object(builder, "MoveItConfigsBuilder", wraps=builder.MoveItConfigsBuilder) as build:
        for _ in range(5):
            result = builder.build_moveit_config(ctx)
            assert result == expected
            result.joint_limits.clear()
            result.trajectory_execution.clear()
        assert build.call_count == 1
        assert builder.build_moveit_config(context(seed)) == expected
        assert build.call_count == 2


def test_changed_or_missing_input_cannot_reuse_prior_measurement(tmp_path, monkeypatch):
    seed = tmp_path / "seed.yaml"
    monkeypatch.setenv("AGX_SYSTEMD_MANAGED", "1")
    ctx = context(seed)
    write_seed(seed, 0.1)
    first = builder.build_moveit_config(ctx)
    write_seed(seed, 0.2)
    second = builder.build_moveit_config(ctx)
    assert second.robot_description != first.robot_description
    ctx.launch_configurations["tcp_offset"] = "[0,0,0.015,0,0,0]"
    assert builder.build_moveit_config(ctx).robot_description != second.robot_description
    seed.unlink()
    with pytest.raises(FileNotFoundError):
        builder.build_moveit_config(ctx)
