"""Exercise extracted Web lifecycle code. No ROS or boot."""
import ast
import os
import socket
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_camera_http import TREE_AST
from agx_studio_web.task_display_binding import TaskDisplayBinding
from agx_task_workflow.dog_ops_web import DogOpsWeb

ORIGIN = "https://studio.example"
CONFIG = {"AGX_TASK_DISPLAY_ORIGIN": ORIGIN, "AGX_TASK_DISPLAY_PORT": "18477"}
PAGE = b'<details class="card result-card" id="detection">'


def prepare(environment, tmp_path, *, inner=False, legacy=False):
    host = next(n for n in TREE_AST.body if getattr(n, "name", "") == "ValveWebNode")
    init = next(n for n in host.body if getattr(n, "name", "") == "__init__")
    close = next(n for n in host.body if getattr(n, "name", "") == "close")
    setup = [n for n in init.body if ast.unparse(n).startswith((
        "self._task_display = None", "if display_v1 is True:", "self.dog_ops = ",
        "if self._task_display:"))]
    assert len(setup) == 4
    shutdown = [n for n in close.body if ast.unparse(n).startswith((
        "display = getattr(", "if display:"))]
    assert len(shutdown) == 3
    calls = []

    def workflow(node, *, report_tasks=False):
        calls.append(report_tasks)
        return DogOpsWeb(Mock(), tmp_path / "jobs.json", report_tasks=report_tasks,
                         start_worker=False)

    def old_workflow(node):
        calls.append(False)
        return DogOpsWeb(Mock(), tmp_path / "jobs.json", start_worker=False)

    node = SimpleNamespace(security=SimpleNamespace(require_login=inner, public_origins=(ORIGIN,)),
                           port=8082, control_port=8083)
    ctx = dict(self=node, DogOpsWeb=old_workflow if legacy else workflow, os=os,
               display_v1=False, _exception_logger=Mock())
    with patch.dict(os.environ, environment, clear=True):
        exec(compile(ast.Module(setup, []), "<display-init>", "exec"), ctx)
    return node, calls, lambda: exec(compile(ast.Module(shutdown, []), "<display-close>", "exec"), ctx)


@pytest.mark.parametrize("config,inner", [
    ({}, False), (CONFIG, True), ({"AGX_TASK_DISPLAY_ORIGIN": ORIGIN}, False),
    (dict(CONFIG, AGX_TASK_DISPLAY_ORIGIN="https://else.invalid"), False),
    (dict(CONFIG, AGX_TASK_DISPLAY_PORT="8083"), False),
    (dict(CONFIG, AGX_TASK_DISPLAY_PORT="invalid"), False),
])
def test_legacy_or_invalid_config(config, inner, tmp_path):
    node, calls, shutdown = prepare(config, tmp_path, inner=inner)
    assert calls == [False]
    assert node.dog_ops.task_feed is None and not hasattr(node, "studio_display")
    shutdown()


@pytest.mark.parametrize("failure", ["legacy", "feed", "missing", "empty", "decode"])
def test_partial_install_uses_one_legacy_owner(tmp_path, failure):
    def read(name, package):
        assert package == "agx_studio_web"
        if name == "state_v1.mjs":
            if failure == "missing":
                raise FileNotFoundError(name)
            if failure == "empty":
                return " "
            if failure == "decode":
                return bytes([255]).decode()
        return "export {}"

    modules = {"agx_task_workflow.task_feed": None} if failure == "feed" else {}
    with patch.dict(sys.modules, modules), \
            patch("agx_studio_web.studio_display_v1.static_text", side_effect=read) as assets, \
            patch("agx_studio_web.task_display_binding.TaskDisplayHost") as listener:
        node, calls, shutdown = prepare(CONFIG, tmp_path, legacy=failure == "legacy")
        assert calls == [False]
        assert node._task_display is None and not hasattr(node, "studio_display")
        if failure in ("legacy", "feed"):
            assets.assert_not_called()
        else:
            assert assets.call_count == 4
        listener.assert_not_called()
        shutdown()


@pytest.fixture
def display_assets():
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "static"
    with patch("agx_studio_web.studio_display_v1.static_text",
               side_effect=lambda name, package: (static / name).read_text()):
        yield


def test_one_workflow_lifecycle(tmp_path, display_assets):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    node, calls, shutdown = prepare(dict(CONFIG, AGX_TASK_DISPLAY_PORT=str(port)), tmp_path)
    try:
        binding = node.studio_display
        assert isinstance(binding, TaskDisplayBinding)
        assert binding.host.wait_ready() == port
        assert calls == [True] and node.dog_ops.task_feed is not None
        assert binding.login.modules == {"task"}
        assert b"studio-display-v1" in binding.attach(PAGE)
    finally:
        shutdown()
    assert not binding.host.diagnostics()["alive"]
    assert binding.attach(PAGE) == PAGE


def test_bind_failure_keeps_legacy_page(tmp_path, display_assets):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        node, calls, shutdown = prepare(dict(CONFIG, AGX_TASK_DISPLAY_PORT=str(port)), tmp_path)
        try:
            with pytest.raises(RuntimeError):
                node.studio_display.host.wait_ready()
            assert node.studio_display.attach(PAGE) == PAGE
            assert calls == [True]
        finally:
            shutdown()


@pytest.mark.parametrize("version", ["current", "legacy", "failure"])
def test_shutdown_signals_workers_before_executor_teardown(tmp_path, version):
    main = next(n for n in TREE_AST.body if getattr(n, "name", "") == "main")
    cleanup = next(n.finalbody for n in main.body if isinstance(n, ast.Try) and n.finalbody)
    node, executor, ros, logger = Mock(), Mock(), Mock(), Mock()
    node.arm.hold_active = True
    ros.ok.return_value = True
    if version == "current":
        node.dog_ops = DogOpsWeb(Mock(), tmp_path / "jobs.json", start_worker=False)
        assert not node.dog_ops._worker_stop.is_set()
    elif version == "legacy":
        node.dog_ops = SimpleNamespace()
    else:
        node.dog_ops.request_worker_stop.side_effect = RuntimeError("fixture")

    def check_shutdown():
        node.workflow.cancel.set.assert_called_once_with()
        node.arm._stop.assert_called_once()
        if version == "current":
            assert node.dog_ops._worker_stop.is_set()
        elif version == "failure":
            logger.warning.assert_called_once()

    executor.shutdown.side_effect = check_shutdown
    exec(compile(ast.Module(cleanup, []), "<web-finally>", "exec"),
         dict(node=node, executor=executor, rclpy=ros, _exception_logger=logger))
    executor.shutdown.assert_called_once_with()
    node.close.assert_called_once_with()
    node.arm.destroy_node.assert_called_once_with()
    node.destroy_node.assert_called_once_with()
    ros.shutdown.assert_called_once_with()


def test_display_only_policy_is_not_control_policy():
    from email.message import Message
    origin = "http://192.168.30.10"
    security = SimpleNamespace(require_login=False, public_origins=(ORIGIN,), allowed_origins=(ORIGIN,))
    config = dict(CONFIG, AGX_TASK_DISPLAY_ORIGIN=origin, AGX_TASK_DISPLAY_ONLY_ORIGIN=origin)
    binding = TaskDisplayBinding(security, DogOpsWeb, config, (8082, 8083))
    assert security.public_origins == security.allowed_origins == (ORIGIN,)
    assert binding.login.modules == {"task"}
    headers = Message()
    headers["Host"] = origin[7:]
    headers["Origin"] = origin
    assert binding._page._allowed(headers)
    headers.replace_header("Origin", ORIGIN)
    assert not binding._page._allowed(headers)
    security.require_login = True
    assert binding.login._security.require_login is True
    with pytest.raises(ValueError):
        TaskDisplayBinding(security, DogOpsWeb, config, (8082, 8083))


@pytest.mark.parametrize("origin", ["http://127.0.0.1", "http://8.8.8.8", "http://0.0.0.0",
                                    "http://192.168.30.1:8083", "https://else.invalid"])
def test_invalid_display_pin(origin):
    config = dict(CONFIG, AGX_TASK_DISPLAY_ORIGIN=origin, AGX_TASK_DISPLAY_ONLY_ORIGIN=origin)
    with pytest.raises(ValueError):
        TaskDisplayBinding(SimpleNamespace(require_login=False), DogOpsWeb, config, (8082, 8083))
