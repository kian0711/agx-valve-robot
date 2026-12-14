"""ASGI in-memory integration tests. No sockets, ROS, credentials or host services."""
import asyncio
import json
from pathlib import Path
import sys
import unittest
import weakref

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agx_studio_web.state_v1 import CONFIG, SOCKET, STATE, StateAdapter
from agx_studio_web.display_transport_v1 import DisplayTransport, Grant

ORIGIN = "https://studio.example"
HEADERS = [(b"host", b"studio.example"), (b"origin", ORIGIN.encode())]
START = 2**54


class Fixture:
    def __init__(self):
        self.time = 10
        self.grant = Grant("one", frozenset({"task", "chassis"}), 15)
        self.lookups = []
        self.state = StateAdapter(lambda: START, task_status=self.lookup)
        self.app = DisplayTransport(self.state, authenticate=lambda _: self.grant,
                                    origin_for=lambda _: ORIGIN, clock=lambda: self.time,
                                    interval=0.005, timeout=0.5)

    def lookup(self, task):
        self.lookups.append(task)
        return dict(header=self.header("Task", 50), task_id=task, phase="running", reason="")

    @staticmethod
    def header(source, n):
        return dict(source=source, instance="boot.1", seq=START + n, observed_ns=START,
                    age_ms=5, valid=True)

    def publish(self, n):
        self.state.publish("task/state", self.header("Task", n),
                           dict(task_id="job1", phase="running", step=str(n), reason=""))
        self.state.publish("chassis/state", self.header("Chassis", n),
                           dict(active=False, nav_state=str(n), localized=True, fault=""))


async def http(app, target, method="GET", headers=HEADERS):
    messages = []

    async def send(msg):
        messages.append(msg)

    path, _, query = target.partition("?")
    await app(dict(type="http", scheme="https", path=path, method=method, headers=headers,
                   query_string=query.encode()), None, send)
    start, body = messages
    assert start["type"] == "http.response.start" and body["type"] == "http.response.body"
    assert dict(start["headers"])[b"cache-control"] == b"no-store"
    assert int(dict(start["headers"])[b"content-length"]) == len(body["body"])
    return start["status"], json.loads(body["body"])


class Peer:
    def __init__(self, app, *, headers=HEADERS, path=SOCKET, blocked=False):
        self.incoming = asyncio.Queue()
        self.outgoing = asyncio.Queue()
        self.writable = asyncio.Event()
        self.started = asyncio.Event()
        self.inflight = self.peak = 0
        if not blocked:
            self.writable.set()
        self.incoming.put_nowait(dict(type="websocket.connect"))
        self.worker = asyncio.create_task(app(
            dict(type="websocket", scheme="wss", path=path, headers=headers),
            self.incoming.get, self.send))

    async def send(self, msg):
        if msg["type"] == "websocket.send":
            self.inflight += 1
            self.peak = max(self.peak, self.inflight)
            self.started.set()
            try:
                await self.writable.wait()
            finally:
                self.inflight -= 1
        self.outgoing.put_nowait(msg)

    async def read(self):
        return await asyncio.wait_for(self.outgoing.get(), 2)

    async def subscribe(self, modules=None, raw=None):
        assert (await self.read())["type"] == "websocket.accept"
        request = dict(type="subscribe", modules=modules or ["chassis", "task"])
        self.incoming.put_nowait(dict(type="websocket.receive", text=raw or json.dumps(request)))

    async def packet(self):
        return json.loads((await self.read())["text"])

    async def close(self):
        self.incoming.put_nowait(dict(type="websocket.disconnect"))
        await asyncio.wait_for(self.worker, 2)


async def exchange():
    """Force slow-reader eviction, deliver the resulting event gap to real JS."""
    f = Fixture()
    f.publish(0)
    peer = Peer(f.app, blocked=True)
    await peer.subscribe()
    await asyncio.wait_for(peer.started.wait(), 2)
    for n in range(1, 26):
        f.publish(n)
    await asyncio.sleep(0.02)
    assert peer.peak == 1 and peer.outgoing.empty()
    peer.writable.set()
    initial, update = await peer.packet(), await peer.packet()
    f.publish(27)  # A separate publisher-side gap after the slow consumer catches up.
    gap = await peer.packet()
    await peer.close()
    assert not f.lookups
    query = STATE + "?modules=task&task_id=job1"
    code, repair = await http(f.app, query)
    assert code == 200 and f.lookups == ["job1"]
    return dict(initial=initial, update=update, gap=gap, query=query, repair=repair)


class TestTransport(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.f = Fixture()
        self.f.publish(0)

    async def test_fail_closed(self):
        for kwargs, code in [
            ({}, 403), ({"authenticate": lambda _: self.f.grant}, 403),
            ({"origin_for": lambda _: ORIGIN}, 401),
            ({"origin_for": lambda _: ORIGIN, "authenticate": lambda _: 1 / 0}, 401),
        ]:
            app = DisplayTransport(self.f.state, **kwargs)
            self.assertEqual((await http(app, CONFIG))[0], code)
            peer = Peer(app)
            self.assertEqual((await peer.read())["code"], code + 4000)
            await peer.close()

    async def test_same_origin(self):
        host, origin = HEADERS
        for headers in ([host], [origin], [host, origin, origin],
                        [host, (b"origin", b"https://studio.example.invalid")],
                        [host, (b"origin", b"http://studio.example")],
                        [host, origin, (b"sec-fetch-site", b"cross-site")],
                        [(b"host", b"other.example"), origin]):
            self.assertEqual((await http(self.f.app, STATE, headers=headers))[0], 403)
            peer = Peer(self.f.app, headers=headers)
            self.assertEqual((await peer.read())["code"], 4403)
            await peer.close()
        same = [host, (b"sec-fetch-site", b"same-origin")]
        self.assertEqual((await http(self.f.app, STATE, headers=same))[0], 200)
        peer = Peer(self.f.app, headers=same)
        self.assertEqual((await peer.read())["code"], 4403)
        await peer.close()

    async def test_http_scoped_and_no_store(self):
        self.f.grant = Grant("two", frozenset({"chassis"}), 12)
        self.assertEqual((await http(self.f.app, CONFIG))[1]["modules"], ["chassis"])
        status, body = await http(self.f.app, STATE)
        self.assertEqual(status, 200)
        self.assertEqual([r["path"] for r in body["items"]], ["/robot/v1/chassis/state"])
        for q, code in [("modules=task&task_id=job1", 403), ("modules=arm,chassis", 403),
                        ("modules=chassis&modules=task", 400), ("modules=arm/jog", 400),
                        ("modules=chassis%2Ctask", 403), ("cmd=x", 400)]:
            self.assertEqual((await http(self.f.app, STATE + "?" + q))[0], code)
        self.assertEqual((await http(self.f.app, STATE, "POST"))[0], 405)
        self.assertEqual((await http(self.f.app, "/api/dog-ops/jobs/job1/poll"))[0], 404)
        self.assertEqual(self.f.lookups, [])
        self.f.time = 12
        self.assertEqual((await http(self.f.app, STATE))[0], 401)

    async def test_revocation_during_task_query(self):
        def lookup(task):
            self.f.grant = None
            return self.f.lookup(task)

        self.f.state.task_status = lookup
        result = await http(self.f.app, STATE + "?modules=task&task_id=job1")
        self.assertEqual(result, (401, {"ok": False}))

    async def test_forbidden_subscriptions(self):
        peer = Peer(self.f.app, path="/control")
        self.assertEqual((await peer.read())["code"], 1008)
        await peer.close()
        for text, code in [
            ('{"type":"subscribe","modules":["arm"]}', 4403),
            ('{"type":"heartbeat"}', 1008),
            ('{"type":"subscribe","modules":["task"],"cmd":"poll"}', 1008),
            ('{"type":"subscribe","modules":["arm"],"modules":["task"]}', 1008),
            ("x" * 4100, 1009),
        ]:
            peer = Peer(self.f.app)
            await peer.subscribe(raw=text)
            self.assertEqual((await peer.read())["code"], code)
            await peer.close()
        self.assertEqual(self.f.lookups, [])

    async def test_revoked_expired_replaced_and_reduced(self):
        for grant, now, code in [
            (None, 10, 4401), (self.f.grant, 15, 4401),
            (Grant("other", self.f.grant.modules, 15), 10, 4401),
            (Grant("one", frozenset({"task"}), 15), 10, 4403),
        ]:
            f = Fixture()
            peer = Peer(f.app)
            await peer.subscribe()
            self.assertEqual((await peer.packet())["type"], "snapshot")
            f.grant, f.time = grant, now
            f.publish(1)
            self.assertEqual((await peer.read())["code"], code)
            await peer.close()

    async def test_blocked_disconnect_releases_cursor(self):
        refs = []
        subscribe = self.f.state.subscribe

        def track(*args):
            cursor = subscribe(*args)
            refs.append(weakref.ref(cursor))
            return cursor

        self.f.state.subscribe = track
        peer = Peer(self.f.app, blocked=True)
        await peer.subscribe()
        await asyncio.wait_for(peer.started.wait(), 2)
        await peer.close()
        self.assertEqual(peer.inflight, 0)
        self.assertIsNone(refs[0]())

    async def test_oversize_output_and_repeated_subscribe(self):
        peer = Peer(self.f.app)
        await peer.subscribe()
        await peer.packet()
        peer.incoming.put_nowait(dict(type="websocket.receive",
                                     text='{"type":"subscribe","modules":["task"]}'))
        self.assertEqual((await peer.read())["code"], 1008)
        await peer.close()
        self.f.state.publish("task/state", self.f.header("Task", 1),
                             dict(task_id="job1", phase="running", step="x" * 262144, reason=""))
        self.assertEqual((await http(self.f.app, STATE))[0], 413)
        peer = Peer(self.f.app)
        await peer.subscribe()
        self.assertEqual((await peer.read())["code"], 1009)
        await peer.close()

    async def test_pending_send_cancelled_when_revoked(self):
        peer = Peer(self.f.app, blocked=True)
        await peer.subscribe()
        await asyncio.wait_for(peer.started.wait(), 2)
        self.f.grant = None
        self.assertEqual((await peer.read())["code"], 4401)
        self.assertEqual(peer.inflight, 0)
        await peer.close()

    async def test_slow_peer_isolated_and_timed_out(self):
        self.f.app.timeout = 0.15
        slow = Peer(self.f.app, blocked=True)
        await slow.subscribe()
        await asyncio.wait_for(slow.started.wait(), 2)
        fast = Peer(self.f.app)
        await fast.subscribe(["chassis"])
        self.assertEqual(len((await fast.packet())["items"]), 1)
        self.assertEqual((await slow.read())["code"], 1013)
        self.assertEqual((slow.peak, slow.inflight), (1, 0))
        await slow.close()
        await fast.close()

    async def test_wire_gap_and_latest(self):
        result = await exchange()
        rows = result["update"]["items"]
        self.assertEqual(len(rows), 17)
        self.assertEqual(rows[0]["header"]["seq"], str(START + 10))
        self.assertEqual(rows[-1]["data"]["nav_state"], "25")
        self.assertEqual(result["repair"]["task"]["task_id"], "job1")


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture"]:
        print(json.dumps(asyncio.run(exchange())))
    else:
        unittest.main()
