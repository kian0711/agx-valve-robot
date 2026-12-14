"""Offline, no ROS imports or live requests. Run from the agx_studio_web package."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agx_studio_web.state_v1 import CONFIG, SOCKET, STATE, MediaView, StateAdapter

BASE = 2**54
MAX = 2**64 - 1


def header(seq=1, **kwargs):
    return {**dict(source="Arm", instance="boot.1", seq=seq, observed_ns=BASE,
                   valid=True, age_ms=4), **kwargs}


def grip(width=12.5):
    return dict(width_mm=width, busy=False,
                event=dict(session="s", client="demo", seq=MAX, phase="succeeded", reason=""))


def subscribe(adapter, *names):
    return adapter.subscribe(SOCKET, {"type": "subscribe", "modules": list(names)})


def fixture():
    """Real Python wire output for the browser regression."""
    a = StateAdapter(lambda: BASE, task_status=lambda task: dict(
        header=header(5, source="Task"), task_id=task, phase="running", reason=""))
    a.publish("gripper/state", header(BASE), grip())
    task = dict(task_id="t1", phase="running", step="verify", reason="")
    a.publish("task/state", header(1, source="Task"), task)
    sub = subscribe(a, "gripper", "task")
    initial = sub.pull()
    a.publish("gripper/state", header(BASE + 1), grip(14))
    a.publish("task/state", header(3, source="Task"), task)
    return dict(initial=initial, update=sub.pull(),
                repair=a.http("GET", STATE + "?modules=task&task_id=t1")[1])


class AdapterTest(unittest.TestCase):
    def setUp(self):
        self.now = BASE
        self.a = StateAdapter(lambda: self.now)

    def test_contract(self):
        contract = Path(__file__).resolve().parents[5] / "docs/interfaces.v1.json"
        from agx_studio_web.state_v1 import FIELDS, EVENTS, PREFIX
        doc = json.loads(contract.read_text())
        topics = {x["path"]: x for x in doc["interfaces"]
                  if x["kind"] == "topic" and "Web" in x["clients"]
                  and x["signature"].startswith("Header,")}
        self.assertEqual(doc["namespace"] + "/", PREFIX)
        self.assertEqual(set(topics), set(FIELDS))
        self.assertEqual(EVENTS, {k for k, v in topics.items() if v["policy"] == "events"})
        for k, v in topics.items():
            names = [s.split(":")[0] for s in v["signature"].split(", ")[1:]]
            self.assertEqual(sorted(names), sorted(FIELDS[k].split()))

    def test_no_commands_or_implicit_queries(self):
        a = StateAdapter(task_status=Mock())
        self.assertEqual(a.http("GET", CONFIG)[1]["state_ws"], SOCKET)
        self.assertEqual(a.http("GET", STATE)[1]["items"], [])
        self.assertEqual(a.http("POST", STATE)[0], 405)
        self.assertEqual(a.http("GET", "/api/dog-ops/jobs/t1/poll")[0], 404)
        for query in ("modules=", "modules=arm&modules=task", "modules=arm/jog",
                      "task_id=t1", "cmd=stop", "modules=task&task_id=../t"):
            self.assertEqual(a.http("GET", STATE + "?" + query)[0], 400)
        for req in ({"type": "heartbeat"}, {"type": "subscribe", "modules": ["arm"], "cmd": "x"}):
            with self.assertRaises(ValueError):
                a.subscribe(SOCKET, req)
        with self.assertRaises(ValueError):
            a.publish("arm/heartbeat", header(), {})
        a.task_status.assert_not_called()
        a.task_status.side_effect = TimeoutError
        self.assertEqual(a.http("GET", STATE + "?modules=task&task_id=t1")[0], 503)
        a.task_status.assert_called_once_with("t1")

    def test_order_restart_expiry_and_copy(self):
        sub = subscribe(self.a, "gripper")
        data = grip()
        self.a.publish("gripper/state", header(10), data)
        data["event"]["phase"] = "failed"
        self.now += 50_000_000
        row = sub.pull()["items"][0]
        self.assertEqual(row["header"]["age_ms"], 54)
        self.assertEqual(row["data"]["event"]["phase"], "succeeded")
        self.assertEqual(row["data"]["event"]["seq"], str(MAX))
        for seq in (9, 10):
            self.assertFalse(self.a.publish("gripper/state", header(seq), grip()))
        self.assertFalse(sub.pull()["items"])
        self.a.publish("gripper/state", header(1, instance="boot.2", age_ms=None), grip())
        self.assertFalse(sub.pull()["items"][0]["header"]["valid"])
        self.assertFalse(self.a.publish("gripper/state", header(11), grip()))
        for seq in (-1, True, MAX + 1):
            with self.assertRaises(ValueError):
                self.a.publish("gripper/state", header(seq), grip())
        with self.assertRaises(ValueError):
            self.a.publish("gripper/state", header(2, instance="boot.2"), grip(float("nan")))

    def test_latest_and_bounded_events(self):
        slow = subscribe(self.a, "arm", "gripper")
        fast = subscribe(self.a, "gripper")
        for n in range(22):
            self.a.publish("arm/events", header(n), {"event": grip()["event"]})
            self.a.publish("gripper/state", header(n), grip(n))
            self.assertEqual(len(fast.pull()["items"]), 1)
            if n == 0:
                self.assertEqual(len(slow.pull()["items"]), 2)
        rows = slow.pull()["items"]
        self.assertEqual(len(rows), 17)
        self.assertEqual(rows[0]["header"]["seq"], "6")
        self.assertEqual(rows[-1]["data"]["width_mm"], 21)
        self.assertEqual(len(subscribe(self.a, "arm").pull()["items"]), 1)
        self.assertEqual(len(self.a.http("GET", STATE + "?modules=arm")[1]["items"]), 1)

    def test_vision_stamp_and_no_overlapping_sources(self):
        a = self.a
        for name in ("left", "right"):
            a.publish("vision/valves", header(source=name),
                      dict(camera_frame=name, image_stamp_ns=MAX, detections=[]))
        rows = a.http("GET", STATE + "?modules=vision")[1]["items"]
        self.assertEqual({r["data"]["camera_frame"] for r in rows}, {"left", "right"})
        self.assertEqual(rows[0]["data"]["image_stamp_ns"], str(MAX))
        self.assertEqual(rows[0]["header"]["age_ms"], 4)
        self.assertFalse(a.http("GET", STATE + "?modules=arm")[1]["items"])

    def test_media_fixture(self):
        camera = Mock(spec=["put", "get"])
        view = MediaView(camera, lambda stream: {"stream": stream})
        camera.get.return_value = (b"fixture", 4.5)
        with view.subscribe("color", live=True) as handle:
            camera.get.assert_not_called()
            self.assertEqual(view.latest_frame(handle), (b"fixture", 4.5))
            camera.get.assert_called_once_with("color", live=True)
        with self.assertRaises(KeyError):
            view.latest_frame(handle)
        self.assertEqual(view.photo_frame("valve"), (b"fixture", 4.5))
        camera.get.assert_called_with("valve")
        self.assertEqual(view.stream_status("color"), {"stream": "color"})
        camera.put.assert_not_called()
        for stream in ("color", "panel"):
            self.a.publish("media/status", header(source="Media"),
                           dict(stream=stream, fps=20, dropped=MAX, viewers=1))
        rows = subscribe(self.a, "media").pull()["items"]
        self.assertEqual({r["series"] for r in rows}, {"color", "panel"})
        self.assertEqual(rows[0]["data"]["dropped"], str(MAX))


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture"]:
        print(json.dumps(fixture()))
    else:
        unittest.main()
