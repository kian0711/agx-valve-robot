import time
import tkinter as tk
import unittest

from app import NeroWindow


class InterfaceSafetyTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.gui = NeroWindow(self.root, "192.168.10.45", "dog", "/home/dog/agx_arm_ws")
        self.gui.connected = True
        self.gui.actual = {"p": [0.1, 0.2, 0.3], "q": [0.0, 0.0, 0.0, 1.0]}
        self.gui.last_telemetry_at = time.monotonic()

    def tearDown(self):
        self.root.destroy()

    def test_stale_feedback_blocks_jog(self):
        self.gui.feedback_fresh = False
        self.assertFalse(self.gui._actual_fresh())
        self.gui._jog(0, 1)
        self.assertIsNone(self.gui.target)

    def test_jog_changes_target_without_sending_command(self):
        self.gui.feedback_fresh = True
        self.gui._reset_target()
        self.gui._jog(0, 1)
        self.assertAlmostEqual(self.gui.target["p"][0], 0.105)
        self.assertIsNone(self.gui.planned_revision)

    def test_prior_telemetry_does_not_clear_pending_plan(self):
        self.gui.pending_operation = "planning"
        self.gui._event({
            "type": "telemetry", "fresh": True, "error": 0, "busy": None,
            "p": [0.1, 0.2, 0.3], "q": [0.0, 0.0, 0.0, 1.0],
            "moveit": True,
        })
        self.assertEqual(self.gui.bridge_busy, "planning")
        self.assertEqual(str(self.gui.plan_button["state"]), "disabled")


if __name__ == "__main__":
    unittest.main()
