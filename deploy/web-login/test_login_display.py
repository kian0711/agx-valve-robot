"""Run offline with deploy/web-login and the Studio, Task and bridge packages on PYTHONPATH."""
import asyncio
from email.message import Message
import http.client
import json
import secrets
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

import login_server
from agx_studio_web.display_transport_v1 import DisplayTransport
from agx_studio_web.gateway_login_v1 import GatewayLogin
from agx_studio_web.state_v1 import CONFIG, SOCKET, STATE, StateAdapter

ORIGIN = "https://console.invalid"


@pytest.fixture
def gateway():
    security = SimpleNamespace(require_login=False, public_origins=(ORIGIN,))
    login = GatewayLogin(security, ORIGIN, {"task"})
    token = secrets.token_urlsafe(32)
    cookie = "HRSRobotSession=" + token
    deadline = time.monotonic() + 30
    login_server.sessions[token] = deadline
    observed = []

    class Handler(login_server.Handler):
        def do_GET(self):
            observed.append((self.path, self.headers.get_all("Cookie")))
            super().do_GET()

    with login_server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            login._connection = lambda: http.client.HTTPConnection(
                "127.0.0.1", server.server_port, timeout=0.2)
            yield login, cookie, token, deadline, observed
        finally:
            server.shutdown()
            thread.join()
            login_server.sessions.pop(token, None)


def scope(cookie, *, ws=False, origin=ORIGIN):
    return dict(type="websocket" if ws else "http", scheme="wss" if ws else "https",
                method="GET", path=SOCKET if ws else CONFIG,
                headers=[(b"host", b"console.invalid"), (b"origin", origin.encode()),
                         (b"cookie", cookie.encode())])


def transport(login):
    return login.wrap(DisplayTransport(StateAdapter(), authenticate=login.authenticate,
                                       origin_for=login.origin_for, interval=0.01))


def test_origin_and_module_policy():
    sec = SimpleNamespace(require_login=False, public_origins=(ORIGIN,))
    for origin, modules in [(ORIGIN, []), (ORIGIN, ["invalid"]), ("https://else.invalid", ["task"])]:
        with pytest.raises(ValueError):
            GatewayLogin(sec, origin, modules)
    sec.require_login = True
    with pytest.raises(ValueError):
        GatewayLogin(sec, ORIGIN, ["task"])


def test_gateway_assets_and_http(gateway):
    login, cookie, token, deadline, observed = gateway
    headers = Message()
    headers["Cookie"] = "other=ignored; " + cookie
    assert login.verify_login(headers)
    assert observed == [("/check", [cookie])]
    headers["Cookie"] = cookie
    assert not login.verify_login(headers)

    async def get(request):
        send = AsyncMock()
        await transport(login)(request, None, send)
        return [call.args[0] for call in send.await_args_list]

    start, data = asyncio.run(get(scope(cookie)))
    assert start["status"] == 200
    assert json.loads(data["body"])["modules"] == ["task"]
    assert token not in repr(data)
    forbidden = dict(scope(cookie), path=STATE, query_string=b"modules=arm")
    assert asyncio.run(get(forbidden))[0]["status"] == 403
    assert login_server.sessions[token] == deadline
    count = len(observed)
    for bad, code in [(scope(cookie, origin="https://else.invalid"), 403),
                      (scope(cookie + "; " + cookie), 401),
                      (scope(""), 401), (scope(cookie + "\r\n"), 401)]:
        assert asyncio.run(get(bad))[0]["status"] == code
    assert len(observed) == count
    login_server.sessions[token] = time.monotonic() - 1
    assert asyncio.run(get(scope(cookie)))[0]["status"] == 401
    assert token not in login_server.sessions


@pytest.mark.parametrize("evict", [True, False])
def test_websocket_revocation_or_expiry(gateway, evict):
    login, cookie, token, deadline, observed = gateway
    if not evict:
        login_server.sessions[token] = time.monotonic() + 0.25

    async def run():
        queue = asyncio.Queue()
        queue.put_nowait(dict(type="websocket.connect"))
        queue.put_nowait(dict(type="websocket.receive",
                              text=json.dumps(dict(type="subscribe", modules=["task"]))))
        sent = []

        async def send(msg):
            sent.append(msg)
            if msg["type"] == "websocket.send" and evict:
                login_server.sessions.pop(token)

        await asyncio.wait_for(transport(login)(scope(cookie, ws=True), queue.get, send), 2)
        assert [x["type"] for x in sent] == [
            "websocket.accept", "websocket.send", "websocket.close"]
        assert sent[-1]["code"] == 4401
        assert len(observed) == (2 if evict else 1)
        assert token not in repr(sent)

    asyncio.run(run())


def test_overload_and_old_gateway_fail_closed(gateway):
    login, cookie, _, _, _ = gateway
    with patch.object(login, "_connection") as make:
        response = make.return_value.getresponse.return_value.__enter__.return_value
        response.status = 204
        for values in [[], ["nan"], ["inf"], ["1"], ["1", "2"], ["bad"]]:
            response.headers.get_all.return_value = values
            assert login._check(cookie) is None
    for _ in range(8):
        assert login._slots.acquire(False)
    assert asyncio.run(login._lookup(cookie)) is None


def test_cancelled_lookup_keeps_capacity_until_worker_returns(gateway):
    login, cookie, _, _, _ = gateway
    entered, finish = threading.Event(), threading.Event()

    def blocked(value):
        entered.set()
        finish.wait(2)

    async def run():
        login._slots = threading.BoundedSemaphore(1)
        with patch.object(login, "_check", blocked):
            task = asyncio.create_task(login._lookup(cookie))
            try:
                for _ in range(100):
                    if entered.is_set():
                        break
                    await asyncio.sleep(0.01)
                assert entered.is_set()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert not login._slots.acquire(False)
            finally:
                finish.set()
            for _ in range(100):
                if login._slots.acquire(False):
                    login._slots.release()
                    return
                await asyncio.sleep(0.01)
            pytest.fail("gateway capacity not released")
    asyncio.run(run())


def test_two_loopback_services_and_real_websocket(gateway, tmp_path):
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed
    from unittest.mock import Mock
    from agx_studio_web.task_display_v1 import serve_task_display
    from agx_task_workflow.dog_ops_web import DogOpsWeb

    login, cookie, token, deadline, observed = gateway

    async def run():
        ops = DogOpsWeb(Mock(), tmp_path / "jobs.json", start_worker=False, report_tasks=True)
        async with serve_task_display(ops, scheme="https", wrap=login.wrap,
                                      authenticate=login.authenticate,
                                      origin_for=login.origin_for) as display:
            host, port = "127.0.0.1", display.port
            reader, writer = await asyncio.open_connection(host, port)
            try:
                request = (f"GET {CONFIG} HTTP/1.1\r\nHost: console.invalid\r\n"
                           f"Sec-Fetch-Site: same-origin\r\nCookie: {cookie}\r\n\r\n")
                writer.write(request.encode("ascii"))
                await writer.drain()
                response = await asyncio.wait_for(reader.read(), 2)
                headers, body = response.split(b"\r\n\r\n", 1)
                assert headers.startswith(b"HTTP/1.1 200")
                assert json.loads(body)["modules"] == ["task"]
                assert token.encode() not in response
            finally:
                writer.close()
                await writer.wait_closed()
            async with connect("ws://console.invalid" + SOCKET, proxy=None,
                               host=host, port=port, origin=ORIGIN,
                               additional_headers={"Cookie": cookie}) as conn:
                await conn.send(json.dumps(dict(type="subscribe", modules=["task"])))
                assert json.loads(await asyncio.wait_for(conn.recv(), 2))["type"] == "snapshot"
                assert login_server.sessions.pop(token) == deadline
                with pytest.raises(ConnectionClosed) as closed:
                    await asyncio.wait_for(conn.recv(), 2)
                assert closed.value.rcvd.code == 4401
        assert len(observed) >= 3

    asyncio.run(run())


def test_legacy_login_issues_a_nonrenewable_session(gateway):
    import hashlib
    from urllib.parse import urlencode

    login, _, _, _, _ = gateway
    salt = secrets.token_bytes(16)
    value = secrets.token_urlsafe(24)
    data = dict(username="offline", salt=salt.hex(),
                hash=hashlib.pbkdf2_hmac("sha256", value.encode(), salt, 200000).hex())
    conn = login._connection()
    conn.timeout = 3
    with patch.object(login_server, "credentials", data, create=True):
        try:
            conn.request("POST", "/login", urlencode(dict(username="offline", password=value)),
                         {"Host": "console.invalid", "Origin": "http://console.invalid"})
            with conn.getresponse() as response:
                assert response.status == 303
                cookie = response.headers["Set-Cookie"].split(";")[0]
        finally:
            conn.close()
    token = cookie.split("=", 1)[1]
    try:
        original = login_server.sessions[token]
        headers = Message()
        headers["Cookie"] = cookie
        assert login.verify_login(headers)
        assert login_server.sessions[token] == original
    finally:
        login_server.sessions.pop(token, None)
