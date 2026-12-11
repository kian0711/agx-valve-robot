import asyncio
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from aiohttp.test_utils import TestClient, TestServer
from aiohttp import web, ClientSession
from robot_fault_monitor import Store, Health, JsonTail, Monitor, make_app, clean

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.path=Path(self.t.name)/"db"
        self.s=Store(self.path,"test","boot-a",event_limit=5,sample_limit=3)
    def tearDown(self):
        self.s.db.close();self.t.cleanup()
    def test_debounce_unknown_never_clears_and_recovery_persists(self):
        h=Health(self.s)
        for _ in range(2):h.observe("collector_link",True)
        self.assertFalse(h.active)
        h.observe("collector_link",True);self.assertIn("collector_link",h.active)
        for _ in range(10):h.observe("collector_link",None)
        h=Health(self.s);self.assertIn("collector_link",h.active)
        for _ in range(3):h.observe("collector_link",False)
        self.assertFalse(h.active)
        self.assertEqual(self.s.recent()[0]["kind"],"recovered")
    def test_immediate_estop_and_no_unknown_recovery(self):
        h=Health(self.s);h.observe("estop",True,count=1)
        h.observe("estop",None)
        self.assertIn("estop",Health(self.s).active)
    def test_bounded_durable_history_and_boot_vs_process_restart(self):
        for i in range(20):self.s.event("test",{"i":i});self.s.sample({"i":i})
        self.assertEqual(len(self.s.recent()),5)
        self.assertEqual(self.s.db.execute("select count(*) from samples").fetchone()[0],3)
        self.s.db.close();self.s=Store(self.path,"test","boot-a")
        self.assertEqual(self.s.recent()[0]["kind"],"recorder_restart")
        self.s.db.close();self.s=Store(self.path,"test","boot-b")
        self.assertEqual(self.s.recent()[0]["kind"],"host_boot")
        self.assertEqual(self.s.recent()[0]["data"]["previous_boot_id"],"boot-a")
    def test_tail_partial_lines_rotation_and_restart(self):
        p=Path(self.t.name)/"log";p.write_text('{"cmd":"posture"}\n')
        tail=JsonTail(self.s,p,"test");tail.poll()
        initial=len(self.s.recent())
        with p.open("a") as f:f.write('{"cmd":"posture","parameters":{"posture":"sit"}}')
        tail.poll();self.assertEqual(len(self.s.recent()),initial)
        with p.open("a") as f:f.write('\n')
        tail.poll();self.assertEqual(self.s.recent()[0]["data"]["record"]["parameters"]["posture"],"sit")
        JsonTail(self.s,p,"test").poll();self.assertEqual(len(self.s.recent()),initial+1)
        p.rename(p.with_suffix(".old"));p.write_text('{"event":"trigger","posture":"stand"}\n')
        tail.poll();self.assertEqual(self.s.recent()[0]["data"]["record"]["posture"],"stand")
    def test_secrets_nonfinite_and_text_are_sanitized(self):
        s=clean({"password":"hidden","msg":"Bearer token=hidden","x":float("nan")})
        self.assertNotIn("hidden",json.dumps(s));self.assertIsNone(s["x"])
    def test_log_sensitive_values_are_not_recorded(self):
        self.s.event("test",{"authorization":"test-secret-value"})
        self.assertNotIn("test-secret-value",json.dumps(self.s.recent()))
    def test_source_fields_do_not_override_recorder_identity(self):
        self.s.event("posture_request",{"source":"g11", "boot_id":"other"})
        data=self.s.recent()[0]["data"]
        self.assertEqual(data["source"],"g11")
        self.assertEqual(data["recorder_boot_id"],"boot-a")

    def test_monotonic_time_and_boot_identity_retained(self):
        e=self.s.recent()[0]
        self.assertGreater(e["monotonic"],0)
        self.assertEqual(e["data"]["boot_id"],"boot-a")

class DeployTests(unittest.TestCase):
    def test_nginx_patch_preserves_auth_and_is_idempotent(self):
        from install_robot_health import patch_nginx
        templates=Path(__file__).resolve().parents[1]/"deploy/robot-health"
        original="server {\n    access_log off;\n    location / {\n        auth_request /_login_check;\n        sub_filter '</head>' '<script existing></script></head>';\n    }\n}"
        patched=patch_nginx(original,templates)
        self.assertEqual(patch_nginx(patched,templates),patched)
        self.assertEqual(patched.count('auth_request /_login_check;'),2)
        self.assertIn('<script existing>',patched)
        self.assertNotIn('$http_authorization',patched)
    def test_nginx_unknown_layout_rejected(self):
        from install_robot_health import patch_nginx
        with self.assertRaises(AssertionError):patch_nginx('unknown',Path('.'))

class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.m=Monitor({"role":"chassis","directory":self.t.name,"source":"http://fixture","credentials":"unused","server_key":"x"*40})
        self.client=TestClient(TestServer(make_app(self.m,start=False)));await self.client.start_server()
    async def asyncTearDown(self):
        await self.client.close();self.m.store.db.close();self.t.cleanup()
    async def test_auth_read_only_routes_and_unknown_initial_state(self):
        self.assertEqual((await self.client.get("/status")).status,401)
        headers={"Authorization":"Bearer "+"x"*40}
        r=await self.client.get("/status",headers=headers)
        d=await r.json();self.assertIsNone(d["update_age_s"])
        self.assertFalse(d["capabilities"]["physical_posture"])
        for path in ("/status","/stand","/recover","/clear_error"):
            self.assertEqual((await self.client.post(path,headers=headers,json={})).status,405)
    async def test_chunked_response_split_inside_unicode_is_read_completely(self):
        payload=json.dumps({"message":"夹爪故障记录"*10000},ensure_ascii=False).encode()
        async def serve(request):
            r=web.StreamResponse(headers={"Content-Type":"application/json"})
            await r.prepare(request)
            # Split both a JSON document and a multibyte UTF-8 sequence.
            for chunk in (payload[:15],payload[15:1001],payload[1001:]):
                await r.write(chunk);await asyncio.sleep(.01)
            await r.write_eof();return r
        app=web.Application();app.router.add_get("/status",serve)
        server=TestServer(app);await server.start_server()
        try:
            async with ClientSession() as session:
                result=await self.m.request_json(session,"GET",str(server.make_url("/status")))
                self.assertEqual(result,json.loads(payload))
        finally:await server.close()

    async def test_oversized_chunked_response_is_rejected(self):
        async def serve(request):return web.Response(body=b"x"*(1024*1024+1))
        app=web.Application();app.router.add_get("/status",serve)
        server=TestServer(app);await server.start_server()
        try:
            async with ClientSession() as session:
                with self.assertRaisesRegex(ValueError,"Oversized"):
                    await self.m.request_json(session,"GET",str(server.make_url("/status")))
        finally:await server.close()

    async def test_request_guard_never_allows_movement(self):
        for method,path in (("POST","/api/nav/tasks/26/run"),("PUT","/enable"),("POST","/api/nav/login/evil")):
            with self.assertRaises(ValueError):
                await self.m.request_json(None,method,"http://fixture"+path)
    async def test_battery_loss_does_not_clear_critical_and_return_clears(self):
        self.m.ws_up=True
        async def nav(s,p):return {"run_id":1,"state":"finished"} if "report" in p else {}
        async def req(*a,**kw):return {"base_driver":{"status":"running"}}
        self.m.nav_get=nav;self.m.request_json=req
        for _ in range(3):
            self.m.latest["/bms_soc"]=(time.monotonic(),{"data":8})
            await self.m.poll_chassis(None)
        self.assertIn("battery_critical",self.m.health.active)
        self.m.latest["/bms_soc"]=(time.monotonic()-30,{"data":8})
        for _ in range(3):await self.m.poll_chassis(None)
        self.assertIn("battery_critical",self.m.health.active)
        self.assertIn("telemetry_stale",self.m.health.active)
        for _ in range(3):
            self.m.latest["/bms_soc"]=(time.monotonic(),{"data":30})
            await self.m.poll_chassis(None)
        self.assertNotIn("battery_critical",self.m.health.active)
        self.assertNotIn("telemetry_stale",self.m.health.active)
        event=next(e for e in self.m.store.recent() if e["kind"]=="task_feedback")
        self.assertFalse(event["data"]["physical_verified"])
    async def test_peer_reconnect_deduplicates_and_stale_does_not_show_fresh(self):
        self.m.c.update(peer="http://fixture",read_key="x")
        p={"store_id":"test","update_age_s":1,"events":[{"id":1,"kind":"host_boot","data":{},"time":1}]}
        async def req(*a,**kw):return p
        self.m.request_json=req
        for _ in range(3):await self.m.poll_peer(None)
        self.assertTrue(self.m.current["chassis_fresh"])
        self.assertEqual(sum(e["kind"]=="chassis_host_boot" for e in self.m.store.recent()),1)
        p["update_age_s"]=30
        for _ in range(3):await self.m.poll_peer(None)
        self.assertFalse(self.m.current["chassis_fresh"])
        self.assertIn("recorder_stale",self.m.health.active)
        p["update_age_s"]=1
        for _ in range(3):await self.m.poll_peer(None)
        self.assertNotIn("recorder_stale",self.m.health.active)
    async def test_cloud_request_receipt_recorded_without_secrets_or_motion(self):
        self.m.c.update(peer="http://fixture",read_key="x")
        async def req(*a,**kw):return {"store_id":"peer","update_age_s":1,"events":[]}
        self.m.request_json=req
        path=str(Path(self.t.name)/"cloud.sqlite")
        self.m.c["cloud_store"]=path
        db=sqlite3.connect(path)
        db.execute("CREATE TABLE posture(key TEXT,action TEXT,status INTEGER,at REAL)")
        db.execute("INSERT INTO posture VALUES ('secret-id','stand',200,1)");db.commit()
        await self.m.poll_peer(None)
        db.execute("INSERT INTO posture VALUES ('secret-id-2','sit',200,2)");db.commit()
        await self.m.poll_peer(None);await self.m.poll_peer(None)
        rows=[e for e in self.m.store.recent() if e["kind"]=="posture_request"]
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]["data"]["posture"],"sit")
        self.assertFalse(rows[0]["data"]["physical_verified"])
        self.assertNotIn('secret-id',json.dumps(rows));db.close()

    async def test_stopped_driver_and_api_failure_are_faults(self):
        async def fail(*a,**kw):raise asyncio.TimeoutError()
        self.m.nav_get=fail;self.m.request_json=fail
        for _ in range(3):await self.m.poll_chassis(None)
        self.assertIn("nav_unavailable",self.m.health.active)
        self.assertIn("driver_unavailable",self.m.health.active)

if __name__=="__main__":unittest.main()
