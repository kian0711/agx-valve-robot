import ast
import copy
import http.client
import json
from pathlib import Path
import threading
import time
import unittest
from types import SimpleNamespace

from server import Console, Rejected, make_server


class Clock:
    def __init__(self): self.now = 100.0
    def __call__(self): return self.now
    def advance(self, amount): self.now += amount


class FakeBridge:
    def __init__(self, events): self.events, self.commands = events, []
    def start(self, *args): pass
    def send(self, data): self.commands.append(data)
    def close(self): pass


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.c = Console(FakeBridge, self.clock, background=False)
        self.c.connect("one", {"mode": "demo"})

    def jog(self, op=1):
        self.c.command("one", {"action":"jog", "op":op, "axis":0,
                               "direction":1, "speed":5, "angular":3})

    def test_demo_moves_only_while_held_and_stops_on_release(self):
        self.jog()
        self.clock.advance(0.1); self.c.tick(0.1)
        self.assertGreater(self.c.telemetry["p"][0], 0.2)
        self.c.command("one", {"action":"stop", "op":1})
        position = self.c.telemetry["p"][:]
        self.clock.advance(0.1); self.c.tick(0.1)
        self.assertEqual(self.c.telemetry["p"], position)

    def test_late_start_cannot_overtake_release(self):
        self.c.stop("one", 4)
        self.clock.advance(2); self.c.tick()
        with self.assertRaises(Rejected): self.jog(4)
        self.assertIsNone(self.c.active)

    def test_browser_heartbeat_timeout_stops(self):
        self.jog(); self.clock.advance(0.7); self.c.tick()
        self.assertIsNone(self.c.active)

    def test_pulse_does_not_create_hold(self):
        self.c.command("one", {"action":"pulse", "hold":999})
        self.assertIsNone(self.c.active)

    def test_late_query_rejection_cannot_clear_motion_lease(self):
        self.c.command("one", {"action":"gripper_step","direction":1,"op":2})
        self.c._event({"type":"gripper","state":"rejected","seq":"web-range"})
        self.assertEqual(self.c.active["op"],2)

    def test_other_tab_cannot_steal_connection(self):
        with self.assertRaises(Rejected): self.c.connect("two", {"mode":"demo"})
        with self.assertRaises(Rejected): self.c.command("two", {"action":"stop"})

    def test_stale_feedback_blocks_motion(self):
        self.clock.advance(1)
        with self.assertRaises(Rejected): self.jog()

    def test_alignment_interlock_is_preserved(self):
        self.c.telemetry["arm_jog_ready"] = False
        self.c.telemetry["arm_jog_reason"] = "joint1 未对齐"
        with self.assertRaisesRegex(Rejected, "joint1"): self.jog()

    def test_max_requires_confirmed_range_and_clearance(self):
        with self.assertRaises(Rejected):
            self.c.command("one", {"action":"gripper_max", "op":1})
        self.c.command("one", {"action":"gripper_max", "op":2,"confirmed":True})
        self.assertEqual(self.c.demo_gripper_target, 100.0)
        self.c.stop("one", 2)
        self.assertIsNone(self.c.demo_gripper_target)

    def test_server_rejects_arbitrary_commands_and_nan(self):
        with self.assertRaises(Rejected): self.c.command("one", {"action":"shell", "op":1})
        with self.assertRaises(Rejected):
            self.c.command("one", {"action":"jog", "op":2,"axis":0,
                                   "direction":1,"speed":float("nan"),"angular":3})

    def test_real_relay_sends_stop_on_timeout_and_needs_ack(self):
        telemetry = copy.deepcopy(self.c.telemetry)
        self.c.disconnect("one")
        self.c.connect("one", {"mode":"real","confirmed":True})
        self.c._event({"type":"hello"})
        self.c._event({"type":"telemetry", **telemetry})
        self.jog()
        self.c.command("one", {"action":"pulse", "hold":1})
        self.assertEqual(self.c.bridge.commands[-1]["cmd"], "jog_heartbeat")
        self.clock.advance(0.7); self.c.tick()
        self.assertEqual(self.c.bridge.commands[-1]["cmd"], "stop")
        self.assertTrue(self.c.stop_unconfirmed)


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.server = make_server(0, Console(background=False))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.host = f"127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown(); self.server.console.close(); self.server.server_close()

    def request(self, path, method="GET", data=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        connection.request(method, path, json.dumps(data) if data is not None else None,
                           headers or {})
        response = connection.getresponse(); body=response.read(); connection.close()
        return response.status, body

    def test_cross_site_and_wrong_host_denied(self):
        self.assertEqual(self.request("/api/session",headers={"Origin":"https://evil.example"})[0],403)
        self.assertEqual(self.request("/",headers={"Host":"evil.example"})[0],403)

    def test_token_required_and_no_path_traversal(self):
        self.assertEqual(self.request("/api/state")[0],403)
        self.assertEqual(self.request("/../server.py")[0],404)

    def test_demo_connect_over_http(self):
        status, body = self.request("/api/session")
        session = json.loads(body)
        headers={"X-Control-Token":session["token"],"X-Client-ID":session["client"],
                 "Content-Type":"application/json","Origin":"http://"+self.host}
        self.assertEqual(self.request("/api/connect","POST",{"mode":"demo"},headers)[0],200)
        status, body=self.request("/api/state",headers=headers)
        self.assertEqual(json.loads(body)["mode"],"demo")


class LateCallbackTests(unittest.TestCase):
    """Execute the real callback methods with fakes, without importing ROS."""
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "nero_tcp_gui" / "remote_bridge.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="Bridge")
        methods = [n for n in cls.body if isinstance(n,ast.FunctionDef)
                   and n.name in ("_plan_result","_execute_accepted","_execute_result","pump")]
        namespace = {"emit":lambda *_:None, "time":time}
        exec(compile(ast.Module(body=methods,type_ignores=[]),str(path),"exec"),namespace)
        self.methods=namespace

    def test_old_plan_does_not_overwrite_new_plan(self):
        state=SimpleNamespace(operation_generation=5,busy="planning",plan="new")
        self.methods["_plan_result"](state,None,1,None,4)
        self.assertEqual(state.plan,"new")
        self.assertEqual(state.busy,"planning")

    def test_late_acceptance_is_cancelled_after_release(self):
        cancelled=[]
        handle=SimpleNamespace(accepted=True,cancel_goal_async=lambda:cancelled.append(True))
        future=SimpleNamespace(result=lambda:handle)
        state=SimpleNamespace(operation_generation=3,busy="executing",stop_futures=[])
        self.methods["_execute_accepted"](state,future,2)
        self.assertEqual(cancelled,[True])

    def test_old_result_cannot_clear_new_goal(self):
        state=SimpleNamespace(operation_generation=4,busy="executing",goal_handle="new")
        self.methods["_execute_result"](state,None,3)
        self.assertEqual(state.goal_handle,"new")

    def test_remote_watchdog_covers_gripper_sequence(self):
        class Stopped(Exception): pass
        def stop(reason): raise Stopped(reason)
        state=SimpleNamespace(client_watchdog_enabled=True,hold_active=False,
                              gripper_busy=True,busy=None,client_heartbeat_at=0.0,_stop=stop)
        with self.assertRaisesRegex(Stopped,"网页控制心跳超时"):
            self.methods["pump"](state)


if __name__ == "__main__": unittest.main()
