"""Isolated lifecycle tests. The gateway fixture binds only an ephemeral loopback."""
import asyncio
from contextlib import asynccontextmanager
from email.message import Message
import logging
from pathlib import Path
import socket
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from websockets.asyncio.client import connect

from test_task_display_v1 import Harness, QUERY, get, packet
from agx_studio_web.task_display_host_v1 import TaskDisplayHost

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "deploy/web-login"))
from test_login_display import ORIGIN, gateway
import login_server


def headers(cookie):
    return [("Host", "console.invalid"), ("Origin", ORIGIN), ("Cookie", cookie)]


def viewer(port, cookie):
    return connect("ws://console.invalid/ws/v1/state", host="127.0.0.1", port=port,
                   origin=ORIGIN, additional_headers=[("Cookie", cookie)], proxy=None,
                   open_timeout=2, close_timeout=1, ping_interval=None)


@pytest.fixture
def workflow(tmp_path):
    h = Harness(tmp_path)
    yield h
    h.ops.poll.assert_not_called()
    assert not h.owner.bridge.mock_calls
    assert not [t for t in threading.enumerate() if t.name == "studio-task-display"]


def test_inert_construction_and_closed_instance(workflow, gateway):
    h, login = workflow, gateway[0]
    h.create()
    with patch("agx_studio_web.task_display_host_v1.serve_task_display") as serve:
        host = TaskDisplayHost(h.owner, login)
        assert host.diagnostics() == dict(state="new", alive=False, port=None, failure=None)
        with pytest.raises(RuntimeError):
            host.wait_ready()
        assert host.close(0) and host.close()
        with pytest.raises(RuntimeError):
            host.start()
        serve.assert_not_called()
    assert h.feed.diagnostics()["pending"] == 1
    with pytest.raises(ValueError):
        TaskDisplayHost(SimpleNamespace(task_feed=None), login)
    with pytest.raises(TypeError):
        TaskDisplayHost(h.owner, None)
    with pytest.raises(ValueError):
        TaskDisplayHost(h.owner, login, port=True)


def test_threaded_http_ws_reconnect_expire_and_static_login(workflow, gateway, caplog):
    h = workflow
    login, cookie, token, deadline, observed = gateway
    key = h.create()
    host = TaskDisplayHost(h.owner, login)
    loops = set()
    original = h.feed.take

    def track():
        loops.add((threading.get_ident(), asyncio.get_running_loop()))
        return original()

    async def scenario():
        with patch.object(h.feed, "take", track):
            host.start()
            try:
                port = await host.aready()
                assert host.diagnostics()["state"] == "running"
                with pytest.raises(RuntimeError):
                    host.start()
                code, body = await get(port, QUERY + key, headers(cookie))
                assert code == 200 and body["task"]["task_id"] == key
                assert (await get(port, "/api/v1/config", headers(cookie)[:-1]))[0] == 401
                assert (await get(port, "/api/v1/state?modules=arm", headers(cookie)))[0] == 403
                async with viewer(port, cookie) as ws:
                    assert (await packet(ws, True))[0]["data"]["task_id"] == key
                    next_id = h.create()
                    assert (await packet(ws))[0]["data"]["task_id"] == next_id
                assert host.diagnostics()["port"] == port
                async with viewer(port, cookie) as ws:
                    assert (await packet(ws, True))[0]["data"]["task_id"] == next_id
                    assert login_server.sessions[token] == deadline
                    with login_server.lock:
                        login_server.sessions.pop(token)
                    await asyncio.wait_for(ws.wait_closed(), 2)
                    assert ws.close_code == 4401
                assert (await get(port, QUERY + key, headers(cookie)))[0] == 401
                assert len(loops) == 1
                thread, loop = next(iter(loops))
                assert loop is not asyncio.get_running_loop() and thread != threading.get_ident()
            finally:
                assert await host.aclose()
            assert loop.is_closed() and host.close(0)
            assert host.diagnostics() == dict(state="closed", alive=False, port=None, failure=None)
            with pytest.raises(ConnectionRefusedError):
                await asyncio.open_connection("127.0.0.1", port)

    caplog.set_level(logging.INFO, logger="agx_studio_web")
    message = Message()
    message["Cookie"] = cookie
    assert login.verify_login(message)
    asyncio.run(scenario())
    assert not login.verify_login(message)
    assert observed and all(path == "/check" for path, _ in observed)
    assert token not in caplog.text and key not in caplog.text


def test_listener_failure_never_consumes_or_restarts(workflow, gateway):
    h, login = workflow, gateway[0]
    h.create()
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        host = TaskDisplayHost(h.owner, login, port=port).start()
        try:
            with pytest.raises(RuntimeError):
                host.wait_ready()
        finally:
            assert host.close()
    assert host.diagnostics()["failure"] == "listener_io"
    assert host.diagnostics()["state"] == "failed"
    with pytest.raises(RuntimeError):
        host.start()
    assert h.feed.diagnostics()["pending"] == 1
    with socket.socket() as check:
        check.bind(("127.0.0.1", port))


def test_duplicate_owner_refused_and_connected_shutdown(workflow, gateway):
    h, login, cookie = workflow, gateway[0], gateway[1]
    host = TaskDisplayHost(h.owner, login).start()

    async def scenario():
        port = await host.aready()
        other = TaskDisplayHost(h.owner, login).start()
        try:
            with pytest.raises(RuntimeError):
                await other.aready()
        finally:
            assert await other.aclose()
        async with viewer(port, cookie) as ws:
            assert not await packet(ws, True)
            host.request_close()
            host.request_close()
            await asyncio.wait_for(ws.wait_closed(), 3)
            assert ws.close_code == 1001
            assert await host.aclose()

    try:
        asyncio.run(scenario())
    finally:
        assert host.close()
    assert host.diagnostics()["state"] == "closed"


def test_cancel_during_startup_without_retry(workflow, gateway):
    entered, exited = threading.Event(), threading.Event()

    @asynccontextmanager
    async def delayed(*args, **kwargs):
        entered.set()
        try:
            await asyncio.Event().wait()
            yield
        finally:
            exited.set()

    with patch("agx_studio_web.task_display_host_v1.serve_task_display", delayed):
        host = TaskDisplayHost(workflow.owner, gateway[0]).start()
        try:
            assert entered.wait(2)
            with pytest.raises(TimeoutError):
                host.wait_ready(.01)
        finally:
            assert host.close(2)
        assert exited.is_set() and host.diagnostics()["state"] == "closed"
        with pytest.raises(RuntimeError):
            host.start()


def test_stalled_login_bounded_close_and_independent_caller_loop(workflow, gateway):
    login, cookie = gateway[:2]
    entered, release = threading.Event(), threading.Event()
    host = TaskDisplayHost(workflow.owner, login)

    def stalled(_):
        entered.set()
        release.wait(3)
        return None

    async def scenario():
        host.start()
        try:
            port = await host.aready()
            request = asyncio.create_task(get(port, "/api/v1/config", headers(cookie)))
            assert await asyncio.to_thread(entered.wait, 1)
            turns = 0
            begin = time.monotonic()
            closing = asyncio.create_task(host.aclose(.04))
            while not closing.done():
                await asyncio.sleep(.002)
                turns += 1
            assert not await closing
            assert turns > 1 and time.monotonic() - begin < 1
            assert host.diagnostics()["state"] == "stopping"
            assert host.diagnostics()["port"] is None
            release.set()
            assert (await request)[0] == 401
        finally:
            release.set()
            assert await host.aclose(4)
        assert not host.diagnostics()["alive"]

    with patch.object(login, "_check", stalled):
        asyncio.run(scenario())


def test_thread_start_failure_and_timeout_validation(workflow, gateway):
    host = TaskDisplayHost(workflow.owner, gateway[0])
    for invalid in (-1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            host.close(invalid)
    assert host.diagnostics()["state"] == "new"
    with patch("agx_studio_web.task_display_host_v1.threading.Thread.start",
               side_effect=RuntimeError("internal")):
        with pytest.raises(RuntimeError, match="cannot start display thread"):
            host.start()
    assert host.diagnostics()["failure"] == "thread_start"
    assert host.close(0)
    with pytest.raises(RuntimeError):
        host.start()
