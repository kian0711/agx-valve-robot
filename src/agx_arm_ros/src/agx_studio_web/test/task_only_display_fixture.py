"""Emit only public display packets from a temporary task-only Studio login."""
import asyncio
import http.client
import json
import secrets
import tempfile
import threading
import time
from types import SimpleNamespace

from test_task_display_host_v1 import (Harness, ORIGIN, QUERY, TaskDisplayHost,
                                       get, headers, login_server, viewer)
from agx_studio_web.gateway_login_v1 import GatewayLogin
from agx_studio_web.state_v1 import CONFIG
from test_display_host_v1 import SUB


async def capture(owner, login, cookie):
    display = TaskDisplayHost(owner.owner, login).start()
    try:
        port = await display.aready()

        async def read(target):
            status, body = await get(port, target, headers(cookie))
            assert status == 200
            return body

        result = {"config": await read(CONFIG)}
        assert result["config"]["modules"] == ["task"]
        async with viewer(port, cookie) as ws:
            async def record(label):
                result[label] = json.loads(await asyncio.wait_for(ws.recv(), 3))

            await ws.send(SUB)
            await record("empty")
            first = owner.create()
            await record("ready")
            owner.ops.cancel(first)  # Only the mocked bridge sees this fixture action.
            await record("cancelled")
            owner.ops.job_delete(first)
            await record("deleted")
            owner.create()
            await record("skipped")
            key = owner.create()
            await record("gap")
            result["repair"] = await read(QUERY + key)
            newer = owner.create()
            await record("newer")
            result["superseded"] = await read(QUERY + key)
            result["latest"] = await read(QUERY + newer)
        async with viewer(port, cookie) as ws:
            await ws.send(SUB)
            result["reconnect"] = json.loads(await asyncio.wait_for(ws.recv(), 3))
        owner.ops.poll.assert_not_called()
        return result
    finally:
        assert await display.aclose()


def exchange():
    security = SimpleNamespace(require_login=False, public_origins=(ORIGIN,))
    login = GatewayLogin(security, ORIGIN, {"task"})
    token = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory() as directory, login_server.ThreadingHTTPServer(
            ("127.0.0.1", 0), login_server.Handler) as gateway:
        login._connection = lambda: http.client.HTTPConnection(
            "127.0.0.1", gateway.server_port, timeout=.2)
        thread = threading.Thread(target=gateway.serve_forever, args=(.02,))
        thread.start()
        try:
            login_server.sessions[token] = time.monotonic() + 30
            result = asyncio.run(capture(Harness(directory), login, "HRSRobotSession=" + token))
            public = json.dumps(result, allow_nan=False)
            assert token not in public and "private-fixture" not in public
            return public
        finally:
            gateway.shutdown()
            thread.join()
            login_server.sessions.pop(token, None)


if __name__ == "__main__":
    print(exchange())
