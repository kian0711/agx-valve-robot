import http.client
import json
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
        self.temp.cleanup()

    def request(self, method, path, data=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        c.request(method, path, json.dumps(data) if data is not None else None, headers or {})
        response = c.getresponse()
        result = response.status, response.read()
        c.close()
        return result

    def test_http_routes_session_and_bad_input(self):
        self.assertEqual(self.request("GET", "/")[0], 200)
        self.assertEqual(self.request("GET", "/../server.py")[0], 404)
        self.assertEqual(self.request("GET", "/api/state", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.request("POST", "/api/command", step())[0], 403)
        token = json.loads(self.request("GET", "/api/session")[1])["token"]
        headers = {"X-Fleet-Token": token}
        self.assertEqual(self.request("POST", "/api/command", step(), headers)[0], 200)
        self.assertEqual(self.request("POST", "/api/command", {"action": []}, headers)[0], 400)
        self.assertEqual(self.request("POST", "/api/robots", {"id": "bumi-01", "mode": "live"}, headers)[0], 409)


if __name__ == "__main__":
    unittest.main()
