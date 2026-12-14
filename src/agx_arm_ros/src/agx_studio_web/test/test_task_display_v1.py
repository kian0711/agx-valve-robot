"""Real DogOps persistence and IPv4 loopback. No worker, device, or login service."""
import asyncio
import json
import math
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from websockets.asyncio.client import connect
from websockets.asyncio.server import ServerConnection
from websockets.exceptions import InvalidStatus

from test_display_host_v1 import COOKIE, SUB, get, until

SRC = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SRC / name) for name in ("agx_arm_bridge", "agx_task_workflow",
                                              "agx_chassis_bridge", "agx_studio_common")]
from agx_task_workflow.dog_ops_web import DogOpsWeb
from agx_studio_web.display_transport_v1 import DisplayTransport, Grant
from agx_studio_web.task_display_v1 import serve_task_display

QUERY = "/api/v1/state?modules=task&task_id="
LOG = "agx_studio_web.task_display_v1"


class Harness:
    def __init__(self, directory):
        with patch("agx_task_workflow.dog_ops_web.DogOpsBridge", return_value=Mock()) as bridge:
            self.owner = DogOpsWeb(Mock(), Path(directory) / "jobs.json",
                                   start_worker=False, report_tasks=True)
            bridge.assert_called_once()
        self.feed = self.owner.task_feed
        self.ops = self.owner.ops
        self.ops.profiles["p"] = {"name": "private-fixture"}
        self.ops.poll = Mock(side_effect=AssertionError("display cannot advance a job"))
        self.allowed = True

    def create(self):
        return self.ops.create_job("p")["id"]

    def login(self, scope):
        if self.allowed and dict(scope["headers"]).get(b"cookie") == COOKIE.encode():
            return Grant("one", frozenset({"task"}), time.monotonic() + 60)

    def serve(self, **options):
        return serve_task_display(self.owner, authenticate=self.login,
                                  origin_for=lambda _: self.origin, **options)

    def bind(self, display):
        self.port = display.port
        self.host = "127.0.0.1:" + str(self.port)
        self.origin = "http://" + self.host
        self.headers = [("Host", self.host), ("Origin", self.origin), ("Cookie", COOKIE)]

    def ws(self):
        return connect("ws://" + self.host + "/ws/v1/state", proxy=None, origin=self.origin,
                       additional_headers=[("Cookie", COOKIE)], ping_interval=None, close_timeout=1)

    async def status(self, key):
        return await get(self.port, QUERY + key, self.headers)


async def packet(ws, first=False):
    if first:
        await ws.send(SUB)
    result = json.loads(await asyncio.wait_for(ws.recv(), 3))
    assert result["type"] == ("snapshot" if first else "update")
    assert result["version"] == "1.0.0" and "private-fixture" not in repr(result)
    return result["items"]


class Integration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.h = Harness(self.directory.name)

    async def asyncTearDown(self):
        self.h.ops.poll.assert_not_called()
        self.assertFalse([t for t in asyncio.all_tasks() if t.get_name() == "web-v1-display"])

    async def test_first_reconnect_cancel_delete_no_progress(self):
        h = self.h
        key = h.create()
        with self.assertLogs(LOG, "INFO") as log:
            async with h.serve() as display:
                h.bind(display)
                async with h.ws() as ws:
                    row, = await packet(ws, True)
                    self.assertEqual((row["data"]["task_id"], row["data"]["phase"]), (key, "ready"))
                self.assertFalse(h.owner.bridge.mock_calls)
                h.ops.cancel(key)  # Test producer only. The bridge is a mock.
                calls = list(h.owner.bridge.mock_calls)
                async with h.ws() as ws:
                    row, = await packet(ws, True)
                    self.assertEqual((row["data"]["phase"], row["data"]["reason"]),
                                     ("unknown", "stop_unconfirmed"))
                    status, body = await h.status(key)
                    self.assertEqual((status, body["task"]["phase"]), (200, "unknown"))
                    h.ops.job_delete(key)
                    row, = await packet(ws)
                    self.assertEqual((row["data"]["phase"], row["data"]["reason"]),
                                     ("unknown", "deleted"))
                    self.assertEqual((await h.status(key))[0], 503)
                self.assertEqual(h.owner.bridge.mock_calls, calls)
                self.assertEqual(display.diagnostics()["counts"]["misses"], 1)
            self.assertFalse(display.running)
            h.create()
            await asyncio.sleep(.07)
            self.assertEqual(h.feed.diagnostics()["pending"], 1)
            with self.assertRaises(ConnectionRefusedError):
                await asyncio.open_connection("127.0.0.1", h.port)
        self.assertTrue(any("started" in line for line in log.output))
        self.assertTrue(any("closed" in line for line in log.output))
        for value in (COOKIE, key, "private-fixture"):
            self.assertNotIn(value, repr(log.output))

    async def test_overflow_and_cross_job_lookup(self):
        h = self.h
        h.create()
        async with h.serve(interval=.01) as display:
            h.bind(display)
            async with h.ws() as ws:
                await packet(ws, True)
                # One synchronous burst overflows both the 64-entry handoff and
                # 16-entry WS history. No production task or hardware callbacks.
                ids = [h.create() for _ in range(70)]
                rows = await packet(ws)
                self.assertEqual(len(rows), 16)
                self.assertEqual(rows[-1]["data"]["task_id"], ids[-1])
                self.assertEqual(int(rows[0]["header"]["seq"]), 56)
                status, result = await h.status(ids[0])
                self.assertEqual(status, 200)
                self.assertEqual(result["task"]["task_id"], ids[0])
                self.assertEqual(result["items"][0]["data"]["task_id"], ids[-1])
                diag = display.diagnostics()
                self.assertEqual(diag["source"]["dropped"], 6)
                self.assertEqual(diag["counts"]["source_missed"], 6)
                self.assertEqual(diag["counts"]["client_missed"], 54)
                self.assertEqual(diag["counts"]["lookups"], 1)
        self.assertFalse(h.owner.bridge.mock_calls)

    async def test_error_isolation_and_recovery(self):
        h = self.h
        h.create()
        with self.assertLogs(LOG, "WARNING") as log:
            async with h.serve(interval=.01) as display:
                h.bind(display)
                with patch.object(h.feed, "take", side_effect=RuntimeError("private-fixture")):
                    h.create()
                    await until(lambda: display.counts["feed_errors"])
                await until(lambda: display.counts["published"] == 2)
                with patch.object(display.state, "publish", side_effect=ValueError("private-fixture")):
                    h.create()
                    await until(lambda: display.counts["publish_errors"])
                key = h.create()
                await until(lambda: display.state.last == 4)
                with patch.object(h.feed, "status", side_effect=RuntimeError("private-fixture")):
                    self.assertEqual((await h.status(key))[0], 503)
                self.assertEqual((await h.status(key))[1]["task"]["task_id"], key)
                self.assertEqual(display.counts["source_missed"], 1)
                self.assertEqual(display.counts["lookup_errors"], 1)
                async with h.ws() as ws:
                    self.assertEqual((await packet(ws, True))[0]["data"]["task_id"], key)
        self.assertNotIn("private-fixture", repr(log.output))

    async def test_no_duplicate_consumer_or_verification_fallback(self):
        h = self.h
        key = h.create()
        async with h.serve() as display:
            h.bind(display)
            with self.assertRaises(RuntimeError):
                async with h.serve():
                    self.fail("second feed consumer")
            with self.assertRaises(ValueError):
                async with serve_task_display(SimpleNamespace(task_feed=None),
                                              authenticate=h.login, origin_for=lambda _: h.origin):
                    self.fail("missing feed")
            with self.assertRaises(ValueError):
                async with serve_task_display(h.owner, authenticate=None, origin_for=lambda _: h.origin):
                    self.fail("missing verifier")
            h.allowed = False
            self.assertEqual((await h.status("unknown"))[0], 401)
            with self.assertRaises(InvalidStatus):
                async with h.ws():
                    self.fail("missing login")
            self.assertEqual(display.counts["lookups"], 0)
        async with h.serve() as again:
            self.assertTrue(again.running)
            h.allowed = True
            h.bind(again)
            self.assertEqual((await h.status(key))[1]["task"]["task_id"], key)

    async def test_async_outer_verifier_and_revocation(self):
        h = self.h
        key = h.create()
        calls = []

        def wrap(app):
            self.assertIsInstance(app, DisplayTransport)

            async def gateway(scope, receive, send):
                calls.append(scope["type"])
                await asyncio.sleep(0)
                if scope["type"] == "http":
                    await send(dict(type="http.response.start", status=403, headers=[
                        (b"cache-control", b"no-store"), (b"content-length", b"0")]))
                    await send(dict(type="http.response.body", body=b""))
                else:
                    await app(scope, receive, send)
            return gateway

        async with h.serve(wrap=wrap) as display:
            h.bind(display)
            self.assertEqual((await h.status(key))[0], 403)
            self.assertEqual(display.counts["lookups"], 0)
            async with h.ws() as ws:
                await packet(ws, True)
                h.allowed = False
                await asyncio.wait_for(ws.wait_closed(), 2)
                self.assertEqual(ws.close_code, 4401)
            self.assertEqual(calls, ["http", "websocket"])
            self.assertEqual(display.counts["denied"], 2)

    async def test_slow_send_isolated_and_counted(self):
        h = self.h
        key = h.create()
        real_send = ServerConnection.send
        blocked = asyncio.Event()

        async def stall(peer, *args, **kwargs):
            if not blocked.is_set():
                blocked.set()
                await asyncio.Future()
            await real_send(peer, *args, **kwargs)

        with patch.object(ServerConnection, "send", stall), self.assertLogs(LOG, "WARNING"):
            async with h.serve(timeout=.3, interval=.01) as display:
                h.bind(display)
                async with h.ws() as slow:
                    await slow.send(SUB)
                    await asyncio.wait_for(blocked.wait(), 1)
                    self.assertEqual((await h.status(key))[0], 200)
                    async with h.ws() as fast:
                        self.assertEqual((await packet(fast, True))[0]["data"]["task_id"], key)
                    await asyncio.wait_for(slow.wait_closed(), 2)
                    self.assertEqual(slow.close_code, 1013)
                    self.assertEqual(display.counts["slow_clients"], 1)
                    self.assertEqual(display.counts["subscribe_timeouts"], 0)


async def benchmark():
    """Same process: real storage, display pump, loopback WS and JSON client."""
    with tempfile.TemporaryDirectory() as tmp:
        h = Harness(tmp)
        async with h.serve() as display:
            h.bind(display)
            async with h.ws() as ws:
                assert not await packet(ws, True)
                now = time.monotonic
                cpu = time.process_time
                begin, before = now(), cpu()
                await asyncio.sleep(1)
                idle = 100 * (cpu() - before) / (now() - begin)
                ages = []
                producer = 0
                start, before = now(), cpu()
                ids = []

                async def produce():
                    nonlocal producer
                    for i in range(60):
                        await asyncio.sleep(max(0, start + i * .05 - now()))
                        t = cpu()
                        ids.append(h.create())
                        producer += cpu() - t

                async def collect():
                    while len(ages) < 60:
                        rows = await packet(ws)
                        end = time.monotonic_ns()
                        for row in rows:
                            assert row["data"]["task_id"] == ids[len(ages)]
                            ages.append((end - int(row["header"]["observed_ns"])) / 1e6)

                await asyncio.gather(produce(), collect())
                elapsed, used = now() - start, cpu() - before
                ages.sort()
                print(json.dumps(dict(samples=len(ages), seconds=round(elapsed, 3),
                      hz=round(len(ages) / elapsed, 2), p50_ms=round(ages[29], 2),
                      p95_ms=round(ages[math.ceil(.95 * len(ages)) - 1], 2),
                      max_ms=round(ages[-1], 2), idle_cpu_pct=round(idle, 2),
                      process_cpu_pct=round(100 * used / elapsed, 2),
                      producer_cpu_pct=round(100 * producer / elapsed, 2),
                      client_and_server_cpu_pct=round(100 * (used - producer) / elapsed, 2))))
                assert not h.owner.bridge.mock_calls
                h.ops.poll.assert_not_called()


if __name__ == "__main__":
    if sys.argv[1:] == ["--bench"]:
        asyncio.run(benchmark())
    else:
        unittest.main()
