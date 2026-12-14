"""Offline checks of the internal feedback profile against Arm and Web."""
import json
from pathlib import Path
import unittest

from agx_arm_bridge.offline_fixtures import Replay, display_records
from agx_studio_web.state_v1 import STATE, StateAdapter

DOCS = Path(__file__).resolve().parents[1] / "docs"
PROFILE = json.loads((DOCS / "interfaces.arm-feedback.v1.1.json").read_text())


class FeedbackContract(unittest.TestCase):
    def setUp(self):
        self.r = Replay()
        self.r.sample()
        self.g = self.r.session("G11", seq=91)
        self.command = dict(cmd="gripper_velocity", client=self.g.key.client,
                            seq=1001, velocity_mm_s=2, lead_mm=1)

    def start(self):
        response = self.g.request("arm/session", op="begin", space="gripper")
        self.assertEqual(response["phase"], "accepted")
        return response

    def test_extension_is_additive_and_internal(self):
        base = json.loads((DOCS / PROFILE["extends"]).read_text())
        self.assertEqual(base["version"], PROFILE["base_version"])
        self.assertEqual(base["namespace"], PROFILE["namespace"])
        self.assertEqual(base["clock"], PROFILE["clock"])
        self.assertEqual(len(base["interfaces"]), 24)
        routes = {item["path"]: item for item in base["interfaces"]}
        view = self.r.arm.snapshot()
        for path, fields in PROFILE["additional_fields"].items():
            self.assertEqual(routes[path]["owner"], PROFILE["producer"])
            for spec in fields.split(", "):
                field, _ = spec.split(":")
                self.assertIn(field, view[path])
                self.assertNotIn(field, {v.split(":")[0] for v in routes[path]["signature"].split(", ")})
        self.assertEqual(view["arm/state"]["owner"], dict(
            session=None, client=None, seq=None, space=None, state="idle"))
        self.assertEqual(view["gripper/state"]["event"]["phase"], "unknown")

    def test_frame_evidence_and_stop_are_distinct(self):
        start = self.start()
        owner = self.r.arm.snapshot()["arm/state"]["owner"]
        self.assertEqual(owner["state"], "starting")
        self.assertEqual(owner["space"], "gripper")
        for field in ("client", "session", "seq"):
            self.assertEqual(owner[field], start[field])
        ack = self.g.legacy(self.command)
        self.assertEqual((ack["seq"], ack["frame"], ack["original_seq"]), (91, 1, 1001))
        self.assertEqual(ack["frame_result"], "unknown")
        self.assertNotIn("result_observed_ns", ack)
        receipt = self.r.now
        self.r.advance(15)
        self.r.sample(stream_owner=self.g.key.client, gripper_busy=True)
        result = self.r.arm.confirm_grip(self.g.key, 1, "streaming", self.r.now)
        self.assertEqual(result["instance"], self.r.arm.snapshot()["arm/state"]["header"]["instance"])
        self.assertEqual(PROFILE["correlation"]["frame"], ["instance", "session", "client", "seq", "frame"])
        self.assertEqual(PROFILE["correlation"]["stop"], ["instance", "session", "client", "seq", "stop_id"])
        for field in PROFILE["correlation"]["frame"]:
            self.assertEqual(result[field], ack[field])
        self.assertGreater(result["result_observed_ns"], receipt)
        self.assertEqual(result["phase"], "running")
        self.assertFalse(result["grasp_holding"])
        self.assertIsNone(self.r.arm.confirm_grip(self.g.key, 1, "holding", self.r.now))
        release = self.g.request("arm/session", op="release", space="gripper")
        self.assertEqual(release["phase"], "canceling")
        self.assertIsNone(self.r.arm.confirm_grip(self.g.key, 1, "streaming", self.r.now))
        final = self.r.stable(release["stop_id"])
        for field in PROFILE["correlation"]["stop"]:
            self.assertEqual(release[field], final[field])
        self.assertEqual(final["phase"], "stopped")

    def test_repeated_read_does_not_refresh_frame_evidence(self):
        self.start()
        self.g.legacy(self.command)
        self.r.advance(15)
        self.r.sample(stream_owner=self.g.key.client, gripper_busy=True)
        at = self.r.now
        self.r.arm.confirm_grip(self.g.key, 1, "streaming", at)
        self.r.advance(20)
        self.r.sample(stream_owner=self.g.key.client, gripper_busy=True)
        data = self.r.arm.snapshot()["gripper/state"]
        self.assertGreater(data["header"]["observed_ns"], at)
        self.assertEqual(data["event"]["result_observed_ns"], at)
        next_frame = self.g.legacy(dict(self.command, seq=1002))
        self.assertEqual(next_frame["frame_result"], "unknown")
        self.assertIsNone(self.r.arm.confirm_grip(self.g.key, 1, "streaming", self.r.now))
        self.assertIsNone(self.r.arm.confirm_grip(self.g.key, 2, "streaming", at))

    def test_display_transitions_share_evidence_without_renewing_it(self):
        web = StateAdapter(lambda: self.r.now)
        stamp = self.r.now
        seen = []

        def inspect_snapshot(state, phase, age):
            view = self.r.arm.snapshot()
            for record in display_records(view):
                web.publish(*record)
            code, body = web.http("GET", STATE + "?modules=arm,gripper")
            self.assertEqual(code, 200)
            rows = {item["path"]: item for item in body["items"]}
            arm = rows["/robot/v1/arm/state"]
            grip = rows["/robot/v1/gripper/state"]
            self.assertEqual(arm["data"]["session_state"], state)
            self.assertEqual(arm["data"]["stop_pending"], state == "stopping")
            self.assertEqual(grip["data"]["event"]["phase"], phase)
            for row in (arm, grip):
                self.assertEqual(row["header"]["observed_ns"], str(stamp))
                self.assertEqual(row["header"]["age_ms"], age)
            seen.append(int(arm["header"]["seq"]))
            return view["arm/events"]

        inspect_snapshot("idle", "unknown", 0)
        self.start()
        inspect_snapshot("starting", "accepted", 0)
        self.g.legacy(self.command)
        events = inspect_snapshot("active", "accepted", 0)
        self.assertEqual(len(events), 2)
        h1, h2 = (event["header"] for event in events)
        self.assertEqual(h2["seq"], h1["seq"] + 1)
        self.assertEqual(h1["observed_ns"], h2["observed_ns"])
        self.r.advance(15)
        self.g.request("arm/session", op="release", space="gripper")
        inspect_snapshot("stopping", "canceling", 15)
        self.assertTrue(all(a < b for a, b in zip(seen, seen[1:])))

    def test_display_is_not_an_internal_confirmation_channel(self):
        self.start()
        self.g.legacy(self.command)
        self.r.advance(10)
        self.r.sample(stream_owner=self.g.key.client, gripper_busy=True)
        self.r.arm.confirm_grip(self.g.key, 1, "streaming", self.r.now)
        web = StateAdapter(lambda: self.r.now)
        view = self.r.arm.snapshot()
        self.assertEqual(view["gripper/state"]["event"]["frame_result"], "streaming")
        for record in display_records(view):
            self.assertTrue(web.publish(*record))
        code, body = web.http("GET", STATE + "?modules=arm,gripper")
        self.assertEqual(code, 200)
        self.assertEqual(body["version"], PROFILE["base_version"])
        by_path = {item["path"]: item["data"] for item in body["items"]}
        self.assertNotIn("owner", by_path["/robot/v1/arm/state"])
        for name in PROFILE["ack_extensions"]:
            path, field = name.split(".")
            event = by_path[PROFILE["namespace"] + "/" + path][field]
            self.assertEqual(set(event), {"session", "client", "seq", "phase", "reason"})
            self.assertEqual(event["seq"], "91")


if __name__ == "__main__":
    unittest.main()
