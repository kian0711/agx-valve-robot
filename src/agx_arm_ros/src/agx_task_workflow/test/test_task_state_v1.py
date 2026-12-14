"""In-process integration with the workflow vocabulary and Web v1 transport."""
import json
import unittest
from unittest.mock import AsyncMock

from agx_task_workflow.dog_ops_workflow import ACTIVE
from agx_task_workflow.task_state_v1 import TaskState
from agx_studio_web.display_transport_v1 import DisplayTransport, Grant
from agx_studio_web.state_v1 import SOCKET, STATE, StateAdapter


class TaskProjectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 1_000_000_000
        self.cache = TaskState("boot-1", ACTIVE, clock=lambda: self.now)
        self.web = StateAdapter(lambda: self.now, task_status=self.cache.status)

    def post(self, seq, phase, key="job"):
        event = self.cache.observe("boot-1", seq, self.now, dict(
            id=key, phase=phase, error="private detail", profile={"map": "private"}))
        self.assertIsNotNone(event)
        self.assertNotIn("private", repr(event))
        self.assertTrue(self.web.publish(*event))
        return event

    def test_progress_and_snapshot_are_independent(self):
        self.post(1, "ready")
        self.assertEqual(self.cache.status("job")["phase"], "ready")
        for seq, step in enumerate(sorted(ACTIVE), 2):
            self.post(seq, step)
            self.assertEqual(self.cache.status("job")["phase"], "running")
        self.post(25, "unrecognized")
        self.assertEqual(self.cache.status("job")["phase"], "unknown")
        event = self.post(26, "failed")
        event[1]["seq"] = 0
        result = self.cache.status("job")
        self.assertNotIn("private", repr(result))
        result["header"].clear()
        self.now += 2_001_999_999
        header = self.cache.status("job")["header"]
        self.assertEqual((header["seq"], header["age_ms"]), (26, 2001))
        self.assertEqual(header["observed_ns"], 1_000_000_000)

    def test_terminal_races_and_restart(self):
        for seq, (step, phase) in enumerate(
                [("cancelled", "unknown"), ("failed", "failed"), ("done", "succeeded")]):
            self.post(2 * seq, step, step)
            self.assertIsNone(self.cache.observe("boot-1", 2 * seq + 1, self.now,
                                                  dict(id=step, phase="arm_running")))
            self.assertEqual(self.cache.status(step)["phase"], phase)
        self.assertEqual(self.cache.status("cancelled")["reason"], "stop_unconfirmed")
        new = TaskState("boot-2", ACTIVE, clock=lambda: self.now)
        self.assertIsNone(new.observe("boot-1", 8, self.now, dict(id="done", phase="done")))
        with self.assertRaises(KeyError):
            new.status("done")

    def test_bad_clock_replay_invalid_fields_and_expiry(self):
        job = dict(id="job", phase="done")
        self.post(3, "standing")
        for seq, stamp in [(3, self.now), (2, self.now), (4, self.now - 1)]:
            self.assertIsNone(self.cache.observe("boot-1", seq, stamp, job))
        for seq, stamp in [(4, 0), (4, self.now + 1), (True, 1), (2**64, 1)]:
            with self.assertRaises(ValueError):
                self.cache.observe("boot-1", seq, stamp, job)
        with self.assertRaises(ValueError):
            self.cache.observe("boot-1", 4, self.now, dict(job, id="bad/id"))
        self.assertEqual(self.cache.status("job")["phase"], "running")
        self.now += 2**32 * 1_000_000
        self.assertFalse(self.cache.status("job")["header"]["valid"])

    def test_reads_do_not_pin_entries(self):
        cache = TaskState("boot-1", ACTIVE, capacity=2, clock=lambda: self.now)
        for i in range(3):
            if i:
                cache.status("0")
            cache.observe("boot-1", i, self.now, dict(id=str(i), phase="done"))
        with self.assertRaises(KeyError):
            cache.status("0")

    async def test_event_gap_recovers_by_authenticated_get_only(self):
        self.post(1, "standing")
        reader = self.web.subscribe(SOCKET, dict(type="subscribe", modules=["task"]))
        reader.pull()
        self.post(2, "done")
        for i in range(3, 25):
            self.post(i, "confirm_stand", "other")
        packet = reader.pull()
        self.assertEqual(len(packet["items"]), 16)
        self.assertNotIn("job", [i["data"]["task_id"] for i in packet["items"]])
        self.now += 123_000_000
        scope = dict(type="http", method="GET", scheme="https", path=STATE,
                     headers=[(b"host", b"robot.test"), (b"origin", b"https://robot.test")],
                     query_string=b"modules=task&task_id=job")

        async def get(module):
            send = AsyncMock()
            app = DisplayTransport(self.web, origin_for=lambda _: "https://robot.test",
                                   authenticate=lambda _: Grant("test", frozenset([module]), 10),
                                   clock=lambda: 2)
            await app(scope, AsyncMock(), send)
            head, body = (c.args[0] for c in send.await_args_list)
            return head["status"], json.loads(body["body"])

        self.assertEqual((await get("arm"))[0], 403)
        code, data = await get("task")
        self.assertEqual(code, 200)
        self.assertEqual(data["task"]["phase"], "succeeded")
        self.assertEqual(data["task"]["header"]["seq"], "2")
        self.assertEqual(data["task"]["header"]["age_ms"], 123)
        self.assertEqual(reader.pull()["items"], [])
        scope["query_string"] = b"modules=task&task_id=missing"
        self.assertEqual((await get("task"))[0], 503)


if __name__ == "__main__":
    unittest.main()
