import http.client
import json
import secrets
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Fleet, FleetError, create_server


def step(targets=None, action="CHEER", duration=1):
    return {"targets": targets or ["bumi-01"], "action": action, "duration": duration}


class FleetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.f = Fleet(self.path)
        self.f.shutdown.set()
        self.f.worker.join()

    def tearDown(self):
        self.f.close()
        self.temp.cleanup()

    def test_batch_reports_each_robot_and_never_cross_targets(self):
        self.f.configure({"id": "bumi-02", "online": False})
        result = self.f.command(step(["bumi-01", "bumi-02"]))["results"]
        self.assertEqual([r["ok"] for r in result], [True, False])
        self.assertEqual(self.f.robots["bumi-03"]["mode"], "待机")

    def start_program(self):
        p = self.f.save_program({"name": "test", "steps": [step(), step(action="DANCE")]})
        self.f.start({"id": p["id"]})
        self.f._advance()

    def test_running_program_locks_manual_control(self):
        self.start_program()
        self.assertFalse(self.f.command(step())["results"][0]["ok"])
        self.assertTrue(self.f.command(step(["bumi-03"]))["results"][0]["ok"])
        with self.assertRaises(FleetError):
            self.f.start({"id": "invalid"})

    def test_cancel_prevents_later_dispatch(self):
        self.start_program()
        self.f.cancel()
        count = len(self.f.snapshot()["logs"])
        self.f.run["deadline"] = 0
        self.f._advance()
        self.assertEqual(self.f.run["status"], "cancelled")
        self.assertEqual(self.f.run["step"], 1)
        self.assertEqual(len(self.f.snapshot()["logs"]), count)
        self.assertIsNone(self.f.robots["bumi-01"]["owner"])

    def test_disconnect_aborts_and_reconnect_does_not_resume(self):
        self.start_program()
        self.f.configure({"id": "bumi-01", "online": False})
        self.assertEqual(self.f.run["status"], "failed")
        self.f.configure({"id": "bumi-01", "online": True})
        self.f.run["deadline"] = 0
        self.f._advance()
        self.assertEqual(self.f.run["step"], 1)

    def test_finish_releases_all_locks(self):
        self.start_program()
        for _ in range(2):
            self.f.run["deadline"] = 0
            self.f._advance()
        self.assertEqual(self.f.run["status"], "completed")
        self.assertIsNone(self.f.robots["bumi-01"]["owner"])

    def test_all_stop_cancels_program_and_manual_action(self):
        self.start_program()
        self.f.command(step(["bumi-05"]))
        self.f.cancel(all_devices=True)
        self.assertTrue(all(r["mode"] == "待机" for r in self.f.robots.values()))
        self.assertEqual(self.f.run["status"], "cancelled")

    def test_preflight_requires_all_online_and_idle(self):
        p = self.f.save_program({"name": "test", "steps": [step(["bumi-01", "bumi-02"])]})
        self.f.configure({"id": "bumi-02", "online": False})
        with self.assertRaises(FleetError):
            self.f.start({"id": p["id"]})
        self.assertEqual(self.f.robots["bumi-01"]["mode"], "待机")

    def test_walk_expires_without_browser_stop(self):
        self.f.command(step(action="WALK", duration=0.1))
        self.f.robots["bumi-01"]["until"] = time.monotonic() - 1
        self.f._advance()
        self.assertEqual(self.f.robots["bumi-01"]["mode"], "待机")

    def test_invalid_commands_rejected_before_any_dispatch(self):
        bad = [step(["bumi-01", "wrong"]), step(duration=float("nan")), step(duration=-1),
               step(duration=True), step(action="WALK", duration=3), step(action="unknown")]
        for command in bad:
            with self.subTest(command=command), self.assertRaises(FleetError):
                self.f.command(command)
        self.assertTrue(all(r["mode"] == "待机" for r in self.f.robots.values()))
        with self.assertRaises(FleetError):
            self.f.save_program({"name": "bad", "steps": [step(action="WALK")]})

    def test_live_mode_is_rejected(self):
        with self.assertRaises(FleetError):
            self.f.configure({"id": "bumi-01", "mode": "live"})

    def test_update_revision_conflict_does_not_overwrite(self):
        p = self.f.save_program({"name": "v1", "steps": [step()]})
        updated = self.f.save_program({**p, "name": "v2"})
        self.assertEqual(updated["revision"], 2)
        with self.assertRaises(FleetError):
            self.f.save_program({**p, "name": "stale"})
        self.assertEqual(self.f.get_program(p["id"])["name"], "v2")

    def test_archived_program_is_recoverable_and_cannot_start(self):
        p = self.f.save_program({"name": "saved", "steps": [step()]})
        self.f.archive_program({"id": p["id"], "archived": True})
        self.assertFalse(self.f.preflight({"id": p["id"]})["ok"])
        with self.assertRaises(FleetError):
            self.f.start({"id": p["id"]})
        self.f.archive_program({"id": p["id"], "archived": False})
        self.assertTrue(self.f.preflight({"id": p["id"]})["ok"])

    def test_start_rechecks_revision_and_device_after_preflight(self):
        p = self.f.save_program({"name": "check", "steps": [step()]})
        self.assertTrue(self.f.preflight({"id": p["id"]})["ok"])
        self.f.save_program({**p, "name": "new version"})
        with self.assertRaises(FleetError):
            self.f.start({"id": p["id"], "revision": 1})
        self.f.configure({"id": "bumi-01", "battery": 10})
        with self.assertRaises(FleetError):
            self.f.start({"id": p["id"], "revision": 2})
        self.assertIsNone(self.f.run)

    def test_fault_aborts_current_program_and_blocks_manual(self):
        self.start_program()
        self.f.configure({"id": "bumi-01", "alarm": "模拟温度报警"})
        self.assertEqual(self.f.run["status"], "failed")
        self.assertFalse(self.f.command(step())["results"][0]["ok"])
        self.assertTrue(self.f.command(step(action="STOP"))["results"][0]["ok"])

    def test_progress_does_not_complete_at_dispatch(self):
        p = self.f.save_program({"name": "progress", "steps": [step(duration=10)]})
        self.f.start({"id": p["id"]})
        self.f._advance()
        self.assertLess(self.f.snapshot()["run"]["progress"], 1)
        self.f.run["deadline"] = time.monotonic() + 5
        self.f.cancel()
        self.assertAlmostEqual(self.f.snapshot()["run"]["progress"], 50, delta=1)

    def test_active_run_uses_immutable_program_snapshot(self):
        p = self.f.save_program({"name": "snapshot", "steps": [step()]})
        self.f.start({"id": p["id"]})
        self.f.save_program({**p, "steps": [step(action="DANCE")]})
        self.assertEqual(self.f.run["steps"][0]["action"], "CHEER")
        self.f.cancel()
        self.assertEqual(self.f.snapshot()["history"][0]["steps"][0]["action"], "CHEER")

    def test_history_records_interrupted_run_after_restart(self):
        self.start_program()
        self.f.close()
        self.f = Fleet(self.path)
        self.assertEqual(self.f.snapshot()["history"][0]["status"], "interrupted")
        self.assertIsNone(self.f.run)

    def test_logs_search_and_pagination_reach_older_records(self):
        for i in range(110):
            self.f.log("command", f"event-{i:03} robot")
        first = self.f.logs_page({"kind": ["command"]})
        last = self.f.logs_page({"kind": ["command"], "page": ["5"]})
        self.assertEqual(first["total"], 110)
        self.assertEqual(first["pages"], 5)
        self.assertEqual(last["items"][-1]["message"], "event-000 robot")
        self.assertEqual(self.f.logs_page({"q": ["event-105"]})["total"], 1)
        self.assertEqual(self.f.logs_page({"q": ["%' OR 1=1 --"]})["total"], 0)

    def test_huge_duration_is_rejected_without_overflow(self):
        with self.assertRaises(FleetError):
            self.f.command(step(duration=10**500))

    def test_restart_persists_config_programs_logs_but_no_execution(self):
        self.f.configure({"id": "bumi-01", "name": "迎宾", "ip": "192.0.2.1"})
        self.start_program()
        self.f.close()
        self.f = Fleet(self.path)
        snap = self.f.snapshot()
        self.assertEqual(snap["robots"][0]["name"], "迎宾")
        self.assertEqual(snap["robots"][0]["ip"], "192.0.2.1")
        self.assertEqual(len(snap["programs"]), 1)
        self.assertGreater(len(snap["logs"]), 2)
        self.assertIsNone(snap["run"])
        self.assertEqual(snap["robots"][0]["mode"], "待机")


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = create_server(0, Path(self.temp.name) / "http.sqlite3")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.server.fleet.close()
        self.server.accounts.close()
        self.temp.cleanup()

    def request(self, method, path, data=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        c.request(method, path, json.dumps(data) if data is not None else None, {"Content-Type": "application/json", "X-Request-ID": secrets.token_hex(16), **(headers or {})})
        response = c.getresponse()
        result = response.status, response.read()
        c.close()
        return result

    def authenticated(self, role='admin'):
        password = secrets.token_urlsafe(24)
        name = 'user_' + secrets.token_hex(4)
        self.server.accounts.create(name, password, role)
        sid = self.server.accounts.login(name, password)
        token = self.server.accounts.session(sid)['token']
        return {'Cookie': 'hrs_session=' + sid, 'X-Fleet-Token': token}, name, password

    def test_http_routes_session_and_bad_input(self):
        self.assertEqual(self.request('GET', '/')[0], 200)
        self.assertEqual(self.request('GET', '/api/state')[0], 401)
        self.assertEqual(self.request('GET', '/app.js')[0], 401)
        self.assertEqual(self.request('POST', '/api/command', step())[0], 401)
        headers, _, _ = self.authenticated()
        self.assertEqual(self.request('GET', '/api/session', headers=headers)[0], 200)
        self.assertEqual(self.request('GET', '/api/state', headers={'Host':'evil.example'})[0], 403)
        self.assertEqual(self.request('POST', '/api/command', step(), headers)[0], 200)
        self.assertEqual(self.request('POST', '/api/command', {'action': []}, headers)[0], 400)
        self.assertEqual(self.request('POST', '/api/robots', {'id':'bumi-01','mode':'live'}, headers)[0], 409)
        self.assertEqual(self.request('GET', '/api/logs?page=invalid', headers=headers)[0], 400)

    def test_readonly_cannot_mutate_or_manage_accounts(self):
        headers, _, _ = self.authenticated('viewer')
        for route, payload in [('/api/command',step()),('/api/stop-all',{}),('/api/robots',{'id':'bumi-01'}),('/api/users/create',{})]:
            self.assertEqual(self.request('POST',route,payload,headers)[0],403)
        self.assertEqual(self.request('GET','/api/users',headers=headers)[0],403)
        self.assertEqual(self.request('GET','/api/state',headers=headers)[0],200)

    def test_maintenance_routes_require_admin_and_preserve_identity(self):
        viewer, _, _ = self.authenticated('viewer')
        operator, _, _ = self.authenticated('operator')
        admin, name, _ = self.authenticated()
        for headers in (viewer, operator):
            self.assertEqual(self.request('GET','/api/maintenance/backup',headers=headers)[0],403)
            self.assertEqual(self.request('GET','/api/maintenance/diagnostics',headers=headers)[0],403)
            self.assertEqual(self.request('POST','/api/maintenance/restore-preview',{},headers)[0],403)
            self.assertEqual(self.request('POST','/api/maintenance/restore',{},headers)[0],403)
            self.assertEqual(self.request('POST','/api/site',{'site_name':'test'},headers)[0],403)
        self.assertEqual(self.request('GET','/api/system',headers=viewer)[0],200)
        status, body = self.request('GET','/api/maintenance/backup',headers=admin)
        self.assertEqual(status,200)
        backup = json.loads(body)
        self.assertNotIn('users',backup)
        status, body = self.request('POST','/api/maintenance/restore-preview',backup,admin)
        self.assertEqual(status,200)
        token = json.loads(body)['token']
        self.assertEqual(self.request('POST','/api/maintenance/restore',{'token':token},admin)[0],200)
        self.assertEqual(json.loads(self.request('GET','/api/session',headers=admin)[1])['name'],name)

    def test_request_receipts_and_manual_session_isolation(self):
        alice, _, _ = self.authenticated('operator')
        bob, _, _ = self.authenticated('operator')
        request_id = secrets.token_hex(16)
        headers = {**alice, 'X-Request-ID': request_id}
        payload = {**step(), 'duration': 30}
        first = json.loads(self.request('POST','/api/command',payload,headers)[1])
        second = json.loads(self.request('POST','/api/command',payload,headers)[1])
        self.assertTrue(first['results'][0]['ok'])
        self.assertTrue(second['replayed'])
        self.assertEqual(first['at'],second['at'])
        self.assertFalse(json.loads(self.request('POST','/api/command',payload,bob)[1])['results'][0]['ok'])
        self.assertEqual(self.request('GET','/api/requests?id='+request_id,headers=alice)[0],200)
        self.assertEqual(self.request('GET','/api/requests?id='+request_id,headers=bob)[0],404)
        self.assertEqual(self.request('POST','/api/command',payload,{**alice,'X-Request-ID':''})[0],400)

    def test_inventory_csv_permissions_atomicity_and_restore(self):
        admin, _, _ = self.authenticated()
        operator, _, _ = self.authenticated('operator')
        header = '位置,设备编号,名称,IP,分组,固件版本,SDK版本'
        lines = ['bumi-01,A01,一号,192.0.2.1,甲,1,3', 'bumi-02,A02,二号,192.0.2.2,甲,1,3']
        payload = {'csv':chr(10).join([header,*lines])}
        route = '/api/inventory'
        original = self.server.maintenance.export()
        self.assertEqual(self.request('POST',route,payload,operator)[0],403)
        self.assertEqual(self.request('POST',route+'/check',payload,admin)[0],200)
        for bad in ('192.0.2.1','127.0.0.1','bad'):
            invalid = {'csv':payload['csv'].replace('192.0.2.2',bad)}
            self.assertEqual(self.request('POST',route,invalid,admin)[0],400)
        self.assertEqual(self.request('POST',route,{'csv':payload['csv'].replace('A02','A01')},admin)[0],400)
        self.assertEqual(original['devices'],self.server.maintenance.export()['devices'])
        self.assertEqual(self.request('POST',route,payload,admin)[0],200)
        backup = self.server.maintenance.export()
        self.assertEqual(backup['devices'][1]['group'],'甲')
        for device in original['devices']:
            for key in ('group','firmware','sdk','code'):
                del device[key]
        for doc in (original,backup):
            plan = self.server.maintenance.preview_restore(doc,'admin')
            self.server.maintenance.restore(plan['token'],'admin')
        self.assertEqual(self.server.fleet.robots['bumi-02']['code'],'A02')

    def test_monitoring_fault_and_connecting_block_actions(self):
        admin, _, _ = self.authenticated()
        for patch, status in [({'connecting':True},'连接中'),({'online':True,'alarm':'模拟跌倒'},'故障'),
                              ({'alarm':'模拟堵转'},'故障')]:
            self.assertEqual(self.request('POST','/api/robots',{'id':'bumi-01',**patch},admin)[0],200)
            r = self.server.fleet.snapshot()['robots'][0]
            self.assertEqual(r['connection'],status)
            self.assertFalse(self.server.fleet.command(step())['results'][0]['ok'])
        self.assertEqual(r['error_code'],'SIM-STALL')
        self.assertTrue(self.server.fleet.logs_page({'kind':['error'],'q':['堵转']})['items'])

    def test_observation_requires_admin_and_explicit_identity(self):
        viewer,_,_=self.authenticated('viewer')
        admin,_,_=self.authenticated()
        route='/api/observer'
        self.assertEqual(self.request('GET','/api/catalog')[0],401)
        catalog=json.loads(self.request('GET','/api/catalog',headers=viewer)[1])
        self.assertEqual(len(catalog['commands']),18)
        self.assertIn('DANCE2',catalog['preview'])
        self.assertEqual(catalog['preview']['TEAR'],'擦眼泪')
        self.assertNotIn('RUN',catalog['preview'])
        self.assertEqual(self.request('GET','/api/frames?id=bumi-01',headers=viewer)[0],403)
        self.assertEqual(self.request('POST',route,{'id':'bumi-01','operation':'connect'},viewer)[0],403)
        self.assertEqual(self.request('POST',route,{'id':'bumi-01','operation':'connect'},admin)[0],409)
        self.assertFalse(self.server.fleet.links.links)

    def test_group_management_and_permissions(self):
        admin,_,_=self.authenticated()
        operator,_,_=self.authenticated('operator')
        data={'targets':['bumi-01','bumi-04'],'group':'表演组'}
        self.assertEqual(self.request('POST','/api/groups',data,operator)[0],403)
        self.assertEqual(self.request('POST','/api/groups',data,admin)[0],200)
        robots=self.server.fleet.robots
        self.assertEqual([r['id'] for r in robots.values() if r['group']=='表演组'],data['targets'])
        self.assertEqual(self.request('POST','/api/groups',{**data,'group':''},admin)[0],200)
        self.assertFalse(robots['bumi-01']['group'])

    def test_fault_acknowledgement_keeps_active_alarm(self):
        admin,_,_=self.authenticated()
        viewer,_,_=self.authenticated('viewer')
        self.server.fleet.configure({'id':'bumi-01','alarm':'模拟跌倒'})
        event=json.loads(self.request('GET','/api/faults?open=1',headers=admin)[1])['items'][0]
        data={'event':event['id'],'note':'现场核对'}
        self.assertEqual(self.request('POST','/api/ack',data,viewer)[0],403)
        self.assertEqual(self.request('POST','/api/ack',data,admin)[0],200)
        self.assertEqual(self.request('POST','/api/ack',data,admin)[0],409)
        self.assertTrue(self.server.fleet.robots['bumi-01']['alarm'])
        self.assertEqual(json.loads(self.request('GET','/api/faults?open=1',headers=admin)[1])['total'],0)

    def test_capture_paging_policy_and_access(self):
        from links import Observer
        admin,_,_=self.authenticated()
        viewer,_,_=self.authenticated('viewer')
        service=self.server.fleet.operations
        cfg=dict(interval=2,timeout=3,stale=6,retry_max=15,record=True)
        data={'id':'bumi-01','policy':cfg}
        self.assertEqual(self.request('POST','/api/policy',data,viewer)[0],403)
        self.assertEqual(self.request('POST','/api/policy',data,admin)[0],200)
        self.assertEqual(self.request('POST','/api/policy',{'id':'bumi-01','policy':{**cfg,'stale':2}},admin)[0],400)
        link=Observer('bumi-01','A','192.0.2.1',cfg,service.capture)
        for n in range(102):
            msg=dict(seq=n+1,age=4,commands=[],nonce='test',code='A',sample=dict(workmode=1,motors=[],bms=dict(battery_soc=90)))
            link.record(json.dumps(msg),'test',0)
        self.assertTrue(link.snapshot()['dds'])
        self.assertEqual(len(link.frames),60)
        route='/api/recordings?id=bumi-01'
        self.assertEqual(self.request('GET',route,headers=viewer)[0],403)
        first=json.loads(self.request('GET',route,headers=admin)[1])
        self.assertEqual(len(first['items']),100)
        second=json.loads(self.request('GET',route+'&before='+str(first['next']),headers=admin)[1])
        self.assertEqual(len(second['items']),2)
        self.assertEqual(json.loads(second['items'][-1]['raw'])['seq'],1)
        self.assertFalse(service.recordings('bumi-02',2**63-1)['items'])

    def test_csrf_origin_and_logout(self):
        headers, _, _ = self.authenticated()
        self.assertEqual(self.request('POST','/api/command',step(),{**headers,'X-Fleet-Token':'wrong'})[0],403)
        self.assertEqual(self.request('POST','/api/command',step(),{**headers,'Origin':'https://example.com'})[0],403)
        self.assertEqual(self.request('POST','/api/logout',{},headers)[0],200)
        self.assertEqual(self.request('GET','/api/state',headers=headers)[0],401)

    def test_password_hash_and_disable_revokes_session(self):
        admin, actor, _ = self.authenticated()
        user, name, password = self.authenticated('operator')
        stored = self.server.accounts.db.execute('SELECT salt,digest FROM users WHERE name=?',(name,)).fetchone()
        self.assertNotIn(password, stored)
        self.assertEqual(self.request('POST','/api/users/status',{'name':name,'enabled':False},admin)[0],200)
        self.assertEqual(self.request('GET','/api/state',headers=user)[0],401)
        self.assertEqual(self.request('POST','/api/users/status',{'name':actor,'enabled':False},admin)[0],400)

    def test_change_password_revokes_sessions_and_rate_limits_login(self):
        headers, name, password = self.authenticated()
        new = secrets.token_urlsafe(24)
        self.assertEqual(self.request('POST','/api/password',{'old':password,'password':new},headers)[0],200)
        self.assertEqual(self.request('GET','/api/state',headers=headers)[0],401)
        for _ in range(5):
            self.assertEqual(self.request('POST','/api/login',{'name':name,'password':'incorrect'})[0],401)
        self.assertEqual(self.request('POST','/api/login',{'name':name,'password':new})[0],429)


if __name__ == "__main__":
    unittest.main()
