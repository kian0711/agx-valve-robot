import asyncio
import base64
import json
from pathlib import Path
import struct
import tempfile
import unittest

from aiohttp import web, WSMsgType
from aiohttp.test_utils import TestClient, TestServer
from robot_gateway import install, pointcloud_xyz

class Video:
    def __init__(self):
        self.clients = 0
    async def acquire(self):
        self.clients += 1
    def release(self):
        self.clients -= 1
    async def next_frame(self, after=0, timeout=1):
        await asyncio.sleep(.02)
        return after + 1, b"\xff\xd8test\xff\xd9"

def cloud(big=False):
    fmt = ">fff" if big else "<fff"
    raw = struct.pack(fmt, 1, 2, 3) + struct.pack(fmt, float("nan"), 2, 3) + b"PAD!"
    raw += struct.pack(fmt, 4, 5, 6) + struct.pack(fmt, 7, 8, 9) + b"PAD!"
    return dict(width=2, height=2, point_step=12, row_step=28, is_bigendian=big,
        header=dict(frame_id="lidar", stamp=dict(sec=1)),
        fields=[dict(name=n, offset=i*4, datatype=7, count=1) for i,n in enumerate("xyz")],
        data=base64.b64encode(raw).decode())

class CloudTest(unittest.TestCase):
    def test_padding_endian_nan_and_sampling(self):
        for endian in (True, False):
            result = pointcloud_xyz(cloud(endian), 10)
            self.assertEqual(result["points"], [[1,2,3],[4,5,6],[7,8,9]])
            self.assertEqual(pointcloud_xyz(cloud(endian), 2)["points"], [[1,2,3],[4,5,6]])
    def test_truncated_and_bad_offsets(self):
        c = cloud();c["data"] = "AA=="
        with self.assertRaises(ValueError):pointcloud_xyz(c)
        c = cloud();c["fields"][0]["offset"] = 11
        with self.assertRaises(ValueError):pointcloud_xyz(c)

class APITest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = dict(device_id="dog-001", api_read_key="r"*40,
            api_control_key="c"*40, action_store=str(Path(self.tmp.name)/"actions.sqlite"),
            nav_credentials_file="/not-used")
        self.calls = []
        self.video = Video()
        await self.new_client()

    async def new_client(self):
        app = web.Application()
        self.g = install(app, self.config, self.video)
        async def nav(method, path, body=None, query=None):
            self.calls.append((method,path,body))
            await asyncio.sleep(.04)
            return 200, {"code":0, "data":{"pose":{"position":{"x":1}}}}
        self.g.nav_json = nav
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.tmp.cleanup()

    def headers(self, control=False, key="request_123"):
        return {"Authorization":"Bearer "+("c" if control else "r")*40,
                "Idempotency-Key":key}

    async def test_permissions_device_scope_and_preflight(self):
        r = await self.client.get("/api/dogs/dog-001/tasks")
        self.assertEqual(r.status,401)
        r = await self.client.post("/api/dogs/dog-001/tasks/1/run",json={},headers=self.headers())
        self.assertEqual(r.status,401)
        r = await self.client.get("/api/dogs/dog-002/tasks",headers=self.headers())
        self.assertEqual(r.status,404)
        self.assertEqual(self.calls,[])
        r = await self.client.options("/api/dogs/dog-001/tasks/1/run",
            headers={"Origin":"https://frontend.example"})
        self.assertEqual(r.status,204)
        self.assertEqual(r.headers["Access-Control-Allow-Origin"],"*")
        r = await self.client.get("/api/dogs/dog-001/tasks",headers=self.headers())
        self.assertEqual((await r.json())["device_id"],"dog-001")

    async def test_native_task_paths_and_replay_survive_restart(self):
        path = "/api/dogs/dog-001/tasks/runs/12/pause"
        r = await self.client.post(path,json={},headers=self.headers(True))
        self.assertEqual(r.status,200)
        self.assertEqual(self.calls[-1],("POST","/tasks/runs/12/pause",{}))
        await self.client.close()
        await self.new_client()
        r = await self.client.post(path,json={},headers=self.headers(True))
        self.assertEqual(r.headers["Idempotency-Replayed"],"true")
        self.assertEqual(len(self.calls),1)
        r = await self.client.post("/api/dogs/dog-001/tasks/7/run",json={},headers=self.headers(True))
        self.assertEqual(r.status,409)
        self.assertEqual(len(self.calls),1)

    async def test_concurrent_duplicates_dispatch_once_and_missing_key(self):
        async def send():
            r=await self.client.post("/api/dogs/dog-001/tasks/1/run",json={},headers=self.headers(True))
            return r.status
        self.assertEqual(await asyncio.gather(send(),send()),[200,200])
        self.assertEqual(len(self.calls),1)
        r=await self.client.post("/api/dogs/dog-001/tasks/2/cancel",json={},
            headers={"Authorization":"Bearer "+"c"*40})
        self.assertEqual(r.status,400)

    async def test_unknown_outcome_is_not_resent(self):
        async def broken(*args,**kwargs):
            self.calls.append("dispatched")
            raise asyncio.TimeoutError()
        self.g.nav_json=broken
        for _ in range(2):
            r=await self.client.post("/api/dogs/dog-001/tasks/1/run",json={},headers=self.headers(True))
            self.assertEqual(r.status,502)
            self.assertEqual((await r.json())["error"]["code"],"outcome_unknown")
        self.assertEqual(len(self.calls),1)

    async def test_pointcloud_snapshot_and_unavailable(self):
        async def ros(*args, **kwargs):return cloud()
        self.g.ros_message=ros
        r=await self.client.get("/api/dogs/dog-001/pointcloud?max_points=2",headers=self.headers())
        self.assertEqual((await r.json())["data"]["returned_points"],2)
        r=await self.client.get("/api/dogs/dog-001/pointcloud?max_points=999999",headers=self.headers())
        self.assertEqual(r.status,400)
        async def unavailable(*args, **kwargs):raise asyncio.TimeoutError()
        self.g.ros_message=unavailable
        r=await self.client.get("/api/dogs/dog-001/pointcloud",headers=self.headers())
        self.assertEqual(r.status,503)

    async def test_chunked_native_response_and_body_error_code(self):
        from robot_gateway import Gateway
        credentials=Path(self.tmp.name)/"nav.json"
        credentials.write_text(json.dumps({"username":"test","password":"test"}))
        self.g.config["nav_credentials_file"]=str(credentials)
        source=web.Application()
        async def login(request):return web.json_response({"token":"native-test"})
        async def chunks(request):
            response=web.StreamResponse(headers={"Content-Type":"application/json"})
            await response.prepare(request)
            payload=json.dumps({"code":0,"data":{"tasks":["x"*4000]}}).encode()
            await response.write(payload[:64])
            await asyncio.sleep(.02)
            await response.write(payload[64:])
            await response.write_eof()
            return response
        async def error(request):return web.json_response({"code":500,"msg":"not localized","data":None})
        source.router.add_post("/api/nav/login",login)
        source.router.add_get("/api/nav/tasks",chunks)
        source.router.add_get("/api/nav/error",error)
        server=TestServer(source);await server.start_server()
        self.g.source=str(server.make_url("")).rstrip("/")
        self.g.nav_json=Gateway.nav_json.__get__(self.g,Gateway)
        try:
            status,data=await self.g.nav_json("GET","/tasks")
            self.assertEqual(status,200)
            self.assertEqual(len(data["data"]["tasks"][0]),4000)
            status,data=await self.g.nav_json("GET","/error")
            self.assertEqual(status,503)
        finally:await server.close()

    async def test_disconnected_mutation_finishes_and_replay_is_safe(self):
        from types import SimpleNamespace
        started=asyncio.Event();release=asyncio.Event()
        async def native(*args,**kwargs):
            self.calls.append("dispatch")
            started.set()
            await release.wait()
            return 200,{"code":0}
        async def body():return {}
        self.g.nav_json=native
        request=SimpleNamespace(headers={"Idempotency-Key":"disconnect_123"},
            match_info={"resource":"tasks","object_id":"1","action":"run"},
            method="POST",json=body)
        task=asyncio.create_task(self.g.mutate(request))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):await task
        release.set()
        await asyncio.gather(*list(self.g.pending))
        result=await self.g.mutate(request)
        self.assertEqual(result.status,200)
        self.assertEqual(len(self.calls),1)

    async def test_ws_auth_and_binary_video_cleanup(self):
        w=await self.client.ws_connect("/api/dogs/dog-001/ws/video")
        await w.send_json({"type":"auth","token":"wrong"})
        await w.receive()
        self.assertEqual(w.close_code,4401)
        self.assertEqual(self.video.clients,0)
        w=await self.client.ws_connect("/api/dogs/dog-001/ws/video")
        await w.send_json({"type":"auth","token":"r"*40})
        self.assertEqual((await w.receive_json())["device_id"],"dog-001")
        m=await w.receive()
        self.assertEqual(m.type,WSMsgType.BINARY)
        self.assertTrue(m.data.startswith(b"\xff\xd8"))
        await w.close()
        await asyncio.sleep(.1)
        self.assertEqual(self.video.clients,0)

    async def test_telemetry_has_freshness_and_never_accepts_commands(self):
        source=web.Application()
        async def ros(request):
            w=web.WebSocketResponse()
            await w.prepare(request)
            await w.receive_json()
            await w.send_json({"op":"publish","topic":"/bms_soc","msg":{"data":27}})
            async for _ in w:pass
            return w
        source.router.add_get("/api/rt",ros)
        server=TestServer(source);await server.start_server()
        self.g.source=str(server.make_url("")).rstrip("/")
        w=await self.client.ws_connect("/api/dogs/dog-001/ws/telemetry")
        await w.send_json({"type":"auth","token":"r"*40})
        await w.receive_json()
        found=False
        for _ in range(6):
            d=await w.receive_json()
            if d["channels"]["battery"]["available"]:
                self.assertEqual(d["channels"]["battery"]["data"],{"data":27})
                self.assertFalse(d["channels"]["gnss"]["available"])
                found=True;break
        self.assertTrue(found)
        await w.send_json({"op":"publish","topic":"/cmd_vel"})
        await w.receive()
        self.assertEqual(w.close_code,4400)
        await w.close();await server.close()

if __name__=="__main__":
    unittest.main()
