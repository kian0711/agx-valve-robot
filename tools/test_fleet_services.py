import asyncio
import unittest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from cloud_video_tunnel import mismatch_count
from live_cloud import LiveCloud
from render_cloud_video_fleet import render
from robot_gateway import install
from test_robot_gateway import cloud


class Fleet(unittest.IsolatedAsyncioTestCase):
    async def test_shared_source_freshness_and_idle_cleanup(self):
        pending = asyncio.Queue()
        opened, closed = [], []
        async def stream():
            opened.append(True)
            try:
                while True:
                    yield await pending.get()
            finally:
                closed.append(True)
        source = LiveCloud(stream, fresh=.03, idle=.12)
        self.addAsyncCleanup(source.close)
        pending.put_nowait(cloud())
        first, second = await asyncio.gather(source.get(), source.get())
        self.assertEqual(first, second)
        self.assertEqual(len(opened), 1)
        await asyncio.sleep(.05)
        pending.put_nowait(cloud())
        with self.assertRaises(asyncio.TimeoutError):
            await source.get(timeout=.03)
        frame = cloud()
        frame["header"]["stamp"]["sec"] += 1
        pending.put_nowait(frame)
        self.assertEqual((await source.get())[0], frame)
        await asyncio.sleep(.16)
        self.assertEqual(closed, [True])
        self.assertIsNone(source.frame)

    async def test_navigation_without_camera_and_scoped_diagnostics(self):
        app = web.Application()
        cfg = dict(device_id="dog-003", api_read_key="r"*40, api_control_key="c"*40,
                   gateway_role="navigation", action_store=":memory:")
        nav = install(app, cfg, None)
        async def fake(method, path, **kwargs):
            self.assertEqual(method, "GET")
            return 200, {"code": 0, "data": None}
        nav.nav_json = fake
        async with TestClient(TestServer(app)) as client:
            headers = {"Authorization": "Bearer "+"r"*40}
            path = "/api/dogs/dog-003/diagnostics/navigation"
            self.assertEqual((await client.get(path)).status, 401)
            r = await client.get(path, headers=headers)
            self.assertEqual(r.headers["X-Service-State"], "online")
            self.assertEqual((await client.get("/api/dogs/dog-003/ws/video",headers=headers)).status,404)
            async with TestClient(TestServer(self.video_app(cfg, client.port))) as lan:
                r = await lan.get("/api/dogs/dog-003/tasks",headers=headers)
                self.assertEqual(r.status,200)
                self.assertEqual((await r.json())["device_id"], "dog-003")
                self.assertEqual((await lan.post("/api/dogs/dog-003/tasks",headers=headers)).status,401)

    @staticmethod
    def video_app(cfg, port):
        app = web.Application()
        install(app, dict(cfg, gateway_role="video", navigation_port=port), None)
        return app

    async def test_no_publisher_is_not_a_network_failure(self):
        app = web.Application()
        gateway = install(app, dict(device_id="dog-003", api_read_key="r"*40,
                          api_control_key="c"*40, gateway_role="spatial"), None)
        async def empty():
            return []
        gateway.cloud_publishers = empty
        async with TestClient(TestServer(app)) as client:
            r = await client.get("/api/dogs/dog-003/diagnostics/pointcloud",
                                 headers={"Authorization":"Bearer "+"r"*40})
            self.assertEqual(r.headers["X-Service-State"], "no_publisher")
            self.assertIsNone(gateway.cloud.worker)

    def test_routes_and_key_isolation(self):
        d = dict(id="dog-001",name="one",remote_port=19011,spatial_port=19016,
                 navigation_port=19014,read_sha256="a"*64,control_port=19013)
        conf, public = render([d], 19017)
        self.assertNotIn("a"*64, public + conf)
        for port, path in [(19014,"tasks/"), (19014,"maps/"), (19016,"pointcloud"),
                           (19016,"ws/telemetry"), (19013,"control/")]:
            self.assertIn(f"127.0.0.1:{port}/api/dogs/dog-001/{path}", conf)
        with self.assertRaises(ValueError):
            render([d], 19014)
        with self.assertRaises(ValueError):
            render([d,dict(id="dog-002",name="two",remote_port=19012,read_sha256="a"*64)],19017)
        self.assertEqual(mismatch_count(2, 401, 502), 3)
        for local, remote in [(None,502),(401,None),(401,401),(401,403)]:
            self.assertEqual(mismatch_count(2,local,remote),0)
