"""Startup logging tests never construct a ROS node or driver."""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

from rclpy.logging import LoggingSeverity
from agx_arm_ctrl.mode_logging import log_startup


def test_shared_logging_without_driver(monkeypatch):
    """Delegate logging to the one shared reader."""
    shared = Mock()
    logger = Mock()
    monkeypatch.setitem(
        sys.modules, "agx_studio_common.mode", SimpleNamespace(load_ros_mode=shared)
    )
    log_startup(logger)
    shared.assert_called_once_with(logger, strict=False)


def test_missing_reader_keeps_production_logging(monkeypatch):
    """Import failure affects logging only."""
    monkeypatch.setitem(sys.modules, "agx_studio_common.mode", None)
    logger = Mock()
    log_startup(logger)
    logger.set_level.assert_called_once_with(LoggingSeverity.INFO)
    logger.error.assert_called_once()
