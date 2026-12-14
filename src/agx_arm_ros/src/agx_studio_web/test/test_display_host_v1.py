"""Only temporary IPv4 loopback sockets and fake login evidence."""
import asyncio
import gc
import json
import logging
import socket
import unittest
import weakref

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from test_display_transport_v1 import CONFIG, STATE, SOCKET, Fixture, Grant, START
from agx_studio_web.display_host_v1 import serve_display

COOKIE = "fixture=display-only"
SUB = json.dumps({"type": "subscribe", "modules": ["task"]})


async def get(port, target, headers):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        lines = [f"GET {target} HTTP/1.1", *(f"{k}: {v}" for k, v in headers), "", ""]
        writer.write("\r\n".join(lines).encode("ascii"))
        await writer.drain()
        data = await asyncio.wait_for(reader.read(), 3)
        head, body = data.split(b"\r\n\r\n", 1)
        status, *fields = head.decode("ascii").split("\r\n")
        values = {k.lower(): v for k, v in (line.split(": ", 1) for line in fields)}
        assert values["cache-control"] == "no-store"
        assert int(values["content-length"]) == len(body)
        return int(status.split()[1]), json.loads(body) if body else None
    finally:
        writer.close()
        await writer.wait_closed()


async def until(predicate):
    async def wait():
        while not predicate():
            await asyncio.sleep(.005)
    await asyncio.wait_for(wait(), 3)


def sessions():
    return [task for task in asyncio.all_tasks() if task.get_name() == "web-v1-display"]


class Loopback(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.f = Fixture()
        self.f.publish(1)
        self.loop = asyncio.get_running_loop()
        self.scopes = {}
        self.f.app.authenticate = self.login
        self.context = serve_display(self.f.app)
        self.server = await self.context.__aenter__()
        host, self.port = self.server.sockets[0].getsockname()
        self.assertEqual(host, "127.0.0.1")
        self.host = f"{host}:{self.port}"
        self.origin = "http://" + self.host
        self.f.app.origin_for = lambda _: self.origin
        self.headers = [("Host", self.host), ("Cookie", COOKIE), ("Origin", self.origin)]

    def login(self, scope):
        if asyncio.get_running_loop() is not self.loop:
            return None
        self.scopes[scope["type"]] = scope
        if dict(scope["headers"]).get(b"cookie") == COOKIE.encode():
            return self.f.grant
        return None

    async def asyncTearDown(self):
        await asyncio.wait_for(self.context.__aexit__(None, None, None), 5)
        self.assertFalse(sessions())
        self.assertFalse(self.server.is_serving())
        self.assertFalse(self.server.connections)

    def ws(self, headers=(), *, origin=None, path=SOCKET, cookie=True):
        fields = [("Cookie", COOKIE)] if cookie else []
        return connect("ws://" + self.host + path, origin=origin or self.origin,
                       additional_headers=fields + list(headers), proxy=None,
                       compression=None, ping_interval=None, open_timeout=2, close_timeout=1)

    async def packet(self, ws):
        return json.loads(await asyncio.wait_for(ws.recv(), 2))

    async def closed(self, ws, code):
        with self.assertRaises(ConnectionClosed):
            await asyncio.wait_for(ws.recv(), 2)
        self.assertEqual(ws.close_code, code)

    async def test_config_state_and_live_subscription_share_one_loop(self):
        fields = self.headers[:2] + [("Sec-Fetch-Site", "same-origin"),
                                    ("Sec-Fetch-Mode", "cors"), ("Sec-Fetch-Dest", "empty"),
                                    ("Forwarded", "proto=https"), ("X-Forwarded-For", "invalid")]
        status, cfg = await get(self.port, CONFIG, fields)
        self.assertEqual((status, cfg["version"], cfg["state_ws"]), (200, "1.0.0", SOCKET))
        self.assertEqual(cfg["modules"], ["chassis", "task"])
        scope = self.scopes["http"]
        self.assertEqual(scope["scheme"], "http")
        self.assertEqual(scope["client"][0], "127.0.0.1")
        self.assertEqual(scope["headers"], [(k.lower().encode(), v.encode()) for k, v in fields[:5]])
        async with self.ws([("Sec-Fetch-Site", "same-origin")]) as ws:
            await ws.send([SUB[:10], SUB[10:]])
            snap = await self.packet(ws)
            self.assertEqual((snap["type"], snap["version"]), ("snapshot", "1.0.0"))
            self.assertEqual(snap["items"][0]["header"]["seq"], str(START + 1))
            self.assertEqual(self.scopes["websocket"]["scheme"], "ws")
            self.assertEqual(dict(self.scopes["websocket"]["headers"])[b"origin"], self.origin.encode())
            self.f.publish(2)
            delta = await self.packet(ws)
            self.assertEqual(delta["type"], "update")
            self.assertEqual(delta["items"][0]["header"]["seq"], str(START + 2))
            status, reply = await get(self.port, STATE + "?modules=task&task_id=job1", self.headers)
            self.assertEqual((status, reply["task"]["task_id"]), (200, "job1"))
            self.assertEqual(self.f.lookups, ["job1"])
            self.assertEqual(self.scopes["http"]["query_string"], b"modules=task&task_id=job1")
        await until(lambda: not sessions())

    async def test_denials_before_upgrade_and_duplicate_evidence(self):
        for target, headers, expected in [
            (CONFIG, self.headers[::2], 401), (CONFIG, self.headers[:2], 403),
            (STATE + "?modules=arm", self.headers, 403),
            (STATE, self.headers + [("Sec-Fetch-Site", "cross-site")], 403),
            ("/other", self.headers, 404),
            (CONFIG, [("Host", "invalid"), ("Origin", self.origin), ("Cookie", COOKIE),
                      ("X-Forwarded-Host", self.host)], 403),
            (CONFIG, self.headers[:2] + [("Origin", self.origin.replace("http:", "https:")),
                                         ("X-Forwarded-Proto", "https")], 403)
        ]:
            self.assertEqual((await get(self.port, target, headers))[0], expected)
        for key, value, status in [("hOsT", self.host, 403), ("Origin", self.origin, 403),
                                   ("Cookie", COOKIE, 400), ("Sec-Fetch-Site", "same-origin", 403),
                                   ("Sec-Fetch-Mode", "cors", 400)]:
            extra = [(key, value)] * (2 if key.startswith("Sec-") else 1)
            self.assertEqual((await get(self.port, CONFIG, self.headers + extra))[0], status)
            with self.assertRaises(InvalidStatus) as exc:
                async with self.ws(extra):
                    self.fail("ambiguous handshake")
            self.assertEqual(exc.exception.response.status_code, status)
        for options, code in [({"cookie": False}, 401), ({"origin": "http://invalid"}, 403),
                              ({"path": SOCKET + "?a=b"}, 403)]:
            with self.assertRaises(InvalidStatus) as exc:
                async with self.ws(**options):
                    self.fail("unauthorized handshake")
            self.assertEqual(exc.exception.response.status_code, code)
            self.assertEqual(exc.exception.response.headers["Cache-Control"], "no-store")
        self.assertFalse(sessions())

    async def test_message_boundaries(self):
        for data, code in [(SUB.encode(), 1008), ('{"type":"subscribe","modules":["arm"]}', 4403),
                           ('{"type":"subscribe","type":"subscribe","modules":["task"]}', 1008),
                           ("x" * 4097, 1009), (["x" * 2048, "y" * 2049], 1009)]:
            async with self.ws() as ws:
                await ws.send(data)
                await self.closed(ws, code)
        async with self.ws() as ws:
            await ws.send(SUB)
            await self.packet(ws)
            await ws.send(SUB)
            await self.closed(ws, 1008)
        self.assertFalse(self.f.lookups)

    async def test_packet_limit_no_subscription_and_missing_origin(self):
        with self.assertRaises(InvalidStatus) as exc:
            async with connect("ws://" + self.host + SOCKET, proxy=None,
                               additional_headers=[("Cookie", COOKIE)]):
                self.fail("Origin required")
        self.assertEqual(exc.exception.response.status_code, 403)
        self.f.app.timeout = .2
        async with self.ws() as ws:
            await self.closed(ws, 1013)
        self.f.state.publish("task/state", self.f.header("Task", 2),
                             dict(task_id="job1", phase="running", step="x" * 262144, reason=""))
        self.assertEqual((await get(self.port, STATE, self.headers))[0], 413)
        async with self.ws() as ws:
            await ws.send(SUB)
            await self.closed(ws, 1009)

    async def test_expiry_revocation_and_reduced_grant(self):
        original = self.f.grant
        for grant, now, code in [(None, 10, 4401), (original, 15, 4401),
                                 (Grant("one", frozenset({"chassis"}), 15), 10, 4403)]:
            self.f.grant, self.f.time = original, 10
            async with self.ws() as ws:
                await ws.send(SUB)
                await self.packet(ws)
                self.f.grant, self.f.time = grant, now
                await self.closed(ws, code)
                status, _ = await get(self.port, STATE + "?modules=task", self.headers)
                self.assertEqual(status, code - 4000)

    async def test_backpressure_does_not_stall_http_or_other_viewer(self):
        self.f.app.timeout = .25
        async with self.ws() as slow:
            peer = next(iter(self.server.connections))
            peer.transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
            slow.transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            slow.transport.pause_reading()
            try:
                self.f.state.publish("task/state", self.f.header("Task", 2),
                                     dict(task_id="job1", phase="running", step="x" * 200000, reason=""))
                await slow.send(SUB)
                await until(lambda: peer.transport.get_write_buffer_size() > 16384)
                self.assertEqual((await get(self.port, CONFIG, self.headers))[0], 200)
                async with self.ws() as fast:
                    await fast.send(json.dumps({"type": "subscribe", "modules": ["chassis"]}))
                    self.assertEqual((await self.packet(fast))["type"], "snapshot")
                await until(lambda: peer.protocol.close_sent is not None)
                self.assertEqual(peer.protocol.close_sent.code, 1013)
            finally:
                slow.transport.resume_reading()
        await until(lambda: not sessions())

    async def test_bad_upgrade_and_disconnect_release_cursor(self):
        with self.assertNoLogs("websockets.server", logging.DEBUG):
            status, _ = await get(self.port, SOCKET, self.headers + [("Upgrade", "websocket")])
        self.assertGreaterEqual(status, 400)
        await until(lambda: not sessions())
        refs = []
        original = self.f.state.subscribe

        def track(*args):
            cursor = original(*args)
            refs.append(weakref.ref(cursor))
            return cursor

        self.f.state.subscribe = track
        async with self.ws() as ws:
            await ws.send(SUB)
            await self.packet(ws)
            ws.transport.abort()
        await until(lambda: not sessions())
        gc.collect()
        self.assertIsNone(refs[0]())

    async def test_trusted_external_scheme_and_shutdown_with_connected_viewer(self):
        self.origin = "https://studio.example"
        async with serve_display(self.f.app, scheme="https") as server:
            port = server.sockets[0].getsockname()[1]
            fields = [("Host", "studio.example"), ("Cookie", COOKIE), ("Origin", self.origin),
                      ("X-Forwarded-Proto", "http")]
            self.assertEqual((await get(port, CONFIG, fields))[0], 200)
            ws = await connect("ws://studio.example" + SOCKET, host="127.0.0.1", port=port,
                               proxy=None, origin=self.origin, additional_headers=[("Cookie", COOKIE)])
            await ws.send(SUB)
            self.assertEqual((await self.packet(ws))["type"], "snapshot")
            self.assertEqual(self.scopes["websocket"]["scheme"], "wss")
        await self.closed(ws, 1001)
        with self.assertRaises(ConnectionRefusedError):
            await asyncio.open_connection("127.0.0.1", port)


if __name__ == "__main__":
    unittest.main()
