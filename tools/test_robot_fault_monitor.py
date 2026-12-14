import asyncio
import os
from unittest.mock import patch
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
    def test_prepared_log_not_live_until_nginx_reopens(self):
        from types import SimpleNamespace
        p = Path(self.t.name)/"robot-health"/"web-posture.log"
        p.parent.mkdir()
        p.touch()
        tail = JsonTail(self.s,p,"web")
        tail.poll()
        saved = self.s.get("tail_web")
        old = Path(self.t.name)/"health-repair.fixture"/"web-posture.pre-reopen"
        old.parent.mkdir()
        p.rename(old)
        p.touch()
        p.with_suffix(".reopen").write_text(str(old))
        with patch("pwd.getpwnam", return_value=SimpleNamespace(pw_uid=os.geteuid()+1)):
            self.assertEqual(tail.poll(), "AwaitingNginxReopen")
        self.assertEqual(self.s.get("tail_web"),saved)
        with patch("pwd.getpwnam", return_value=SimpleNamespace(pw_uid=os.geteuid())):
            self.assertIsNone(tail.poll())
            self.assertEqual(self.s.get("tail_web"), [p.stat().st_ino, 0])
            with patch.object(self.s, "put") as put:
                self.assertIsNone(tail.poll())
                put.assert_not_called()
            old.write_text("unprocessed")
            p.write_text('{"cmd":"posture"}\n')
            self.assertEqual(tail.poll(), "PendingPreviousWebLog")
            self.assertEqual(tail.poll(), "PendingPreviousWebLog")
            self.assertEqual(old.read_text(), "unprocessed")
            self.assertEqual(sum(e["kind"] == "posture_request" for e in self.s.recent()), 1)
            old.rename(old.with_suffix(".aside"))
            self.assertEqual(tail.poll(), "UnverifiedPreviousWebLog")
            old.symlink_to(p)
            self.assertEqual(tail.poll(), "UnverifiedPreviousWebLog")
            p.with_suffix(".reopen").write_bytes(b"\xff")
            self.assertEqual(tail.poll(), "UnverifiedPreviousWebLog")

    def test_partial_first_line_survives_rotation_and_restart(self):
        p = Path(self.t.name)/"backend.log"
        p.write_text("history\n")
        tail = JsonTail(self.s, p, "backend")
        tail.poll()
        p.rename(p.with_suffix(".old"))
        p.write_text('{"cmd":')
        tail.poll()
        self.assertEqual(self.s.get("tail_backend"), [p.stat().st_ino, 0])
        with p.open("a") as f:
            f.write('"posture"}\n')
        JsonTail(self.s, p, "backend").poll()
        self.assertEqual(self.s.get("tail_backend"), [p.stat().st_ino, p.stat().st_size])
        self.assertEqual(self.s.recent()[0]["kind"], "posture_request")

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
    def test_audit_mode_survives_umask_and_reinstall(self):
        from install_robot_health import prepare_web_log
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/"web-posture.log"
            previous = os.umask(0o077)
            try:
                prepare_web_log(root)
            finally:
                os.umask(previous)
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            path.write_text("preserve")
            path.chmod(0o600)
            inode = path.stat().st_ino
            prepare_web_log(root)
            prepare_web_log(root)
            self.assertEqual(path.stat().st_ino, inode)
            self.assertEqual(path.read_text(), "preserve")
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            path.unlink()
            path.symlink_to(root/"other")
            with self.assertRaises(RuntimeError):
                prepare_web_log(root)

    def test_nginx_owned_log_fix_only_changes_mode(self):
        from install_robot_health import prepare_web_log
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/"web-posture.log"
            path.touch(mode=0o600)
            uid = os.geteuid()+1
            info = SimpleNamespace(st_mode=path.stat().st_mode, st_uid=uid,
                                   st_gid=os.getegid(), st_nlink=1)
            with patch.object(Path, "lstat", return_value=info), \
                    patch("pwd.getpwnam", return_value=SimpleNamespace(pw_uid=uid)), \
                    patch("subprocess.run") as run:
                prepare_web_log(root)
                run.assert_called_once_with(["sudo", "chmod", "0640", str(path)], check=True)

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
    async def test_tail_denied_isolated_then_replayed_once(self):
        self.m.c.update(peer="http://fixture",read_key="x")
        async def peer(*a, **kw):
            return {"store_id":"peer","update_age_s":1,"events":[]}
        self.m.request_json = peer
        paths = [Path(self.t.name)/name for name in ("web","backend")]
        for path in paths:
            path.touch()
        self.m.tails = [JsonTail(self.m.store,p,p.name) for p in paths]
        await self.m.poll_peer(None)
        before = self.m.store.get("tail_web")
        for path in paths:
            path.write_text('{"cmd":"posture"}\n')
        original = Path.open
        def denied(path, *args, **kw):
            if path == paths[0]:
                raise PermissionError("private details")
            return original(path, *args, **kw)
        with patch.object(Path, "open", denied):
            for _ in range(3):
                await self.m.poll_peer(None)
        self.assertTrue(self.m.current["chassis_fresh"])
        self.assertEqual(self.m.current["audit_unavailable"], {"web":"PermissionError"})
        self.assertNotIn("private details",json.dumps(self.m.snapshot()))
        self.assertEqual(self.m.store.get("tail_web"),before)
        self.assertEqual(sum(e["kind"]=="fault" for e in self.m.store.recent()),1)
        self.assertEqual(sum(e["kind"]=="posture_request" for e in self.m.store.recent()),1)
        for _ in range(2):
            await self.m.poll_peer(None)
        self.assertNotIn("audit_unavailable",self.m.health.active)
        self.assertEqual(self.m.current["audit_unavailable"],{})
        self.assertEqual(sum(e["kind"]=="posture_request" for e in self.m.store.recent()),2)
        paths[0].unlink()
        await self.m.poll_peer(None)
        self.assertEqual(self.m.current["audit_unavailable"], {"web":"FileNotFoundError"})
        paths[0].write_text('{"cmd":"posture"}\n')
        await self.m.poll_peer(None)
        self.assertEqual(self.m.current["audit_unavailable"],{})

    async def test_store_permission_error_still_propagates(self):
        p=Path(self.t.name)/"audit"
        p.touch()
        with patch.object(self.m.store, "put", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                JsonTail(self.m.store, p, "web").poll()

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
