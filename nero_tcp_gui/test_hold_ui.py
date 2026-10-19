import time
import tkinter as tk
import unittest
from unittest.mock import patch

from hold_app import HoldWindow


class FakeBridge:
    def __init__(self):
        self.commands = []

    def send(self, command):
        self.commands.append(command)


class HoldInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.gui = HoldWindow(self.root, "192.168.10.45", "dog", "/home/dog/agx_arm_ws")
        self.gui.bridge = FakeBridge()
        self.gui.connected = True
        self.gui.fresh = True
        self.gui.planner_ready = True
        self.gui.arm_jog_ready = True
        self.gui.last_telemetry_at = time.monotonic()
        self.gui._buttons()

    def tearDown(self):
        self.root.destroy()

    def test_press_sends_start_and_heartbeat_release_sends_stop(self):
        self.gui._press(0, 1, self.gui.buttons[1])
        self.assertEqual([item["cmd"] for item in self.gui.bridge.commands],
                         ["jog_start", "jog_heartbeat"])
        self.assertEqual(self.gui.bridge.commands[0]["speed_mm_s"], 5.0)
        self.assertEqual(self.gui.bridge.commands[0]["speed_deg_s"], 3.0)
        self.assertTrue(self.gui.holding)
        self.gui._release()
        self.assertEqual(self.gui.bridge.commands[-1]["cmd"], "jog_stop")
        self.assertFalse(self.gui.holding)
        self.assertTrue(self.gui.stopping)
        self.gui._release()
        self.assertEqual(len(self.gui.bridge.commands), 3)

    def test_stale_feedback_cannot_start_hold(self):
        self.gui.fresh = False
        self.gui._press(0, 1, self.gui.buttons[1])
        self.assertFalse(self.gui.holding)
        self.assertEqual(self.gui.bridge.commands, [])

    def test_buttons_wait_for_stop_ack_and_zero_velocity(self):
        self.gui._press(0, 1, self.gui.buttons[1])
        self.gui._release()
        self.gui._event({"type": "jog", "state": "stopped", "message": "已停止"})
        self.assertFalse(self.gui._ready())
        self.gui.stop_at -= 0.3
        self.gui._event({"type": "telemetry", "fresh": True, "error": 0,
                         "moveit": True, "arm_jog_ready": True,
                         "velocity": [0.0] * 7,
                         "p": [0.0, 0.0, 0.0], "q": [0.0, 0.0, 0.0, 1.0]})
        self.assertFalse(self.gui.stopping)
        self.assertTrue(self.gui._ready())

    def test_gripper_opens_five_mm_without_arm_command(self):
        self.gui.gripper_data = {"width_mm": 19.719, "max_mm": 100.0, "force_n": 0.1,
                                  "fresh": True, "enabled": True,
                                  "homed": False, "fault": False, "busy": False}
        self.gui._gripper_step(1)
        self.assertEqual(len(self.gui.bridge.commands), 1)
        command = self.gui.bridge.commands[0]
        self.assertEqual(command["cmd"], "gripper_command")
        self.assertAlmostEqual(command["target_mm"], 24.719)
        self.assertEqual(command["force_n"], 0.5)
        self.assertTrue(self.gui.gripper_pending)
        self.assertFalse(self.gui._ready())

    def test_gripper_fault_blocks_button(self):
        self.gui.gripper_data = {"width_mm": 20.0, "max_mm": 100.0, "fresh": True,
                                  "enabled": True, "fault": True, "busy": False}
        self.gui._gripper_step(-1)
        self.assertEqual(self.gui.bridge.commands, [])

    def test_gripper_above_configured_limit_blocks_button(self):
        self.gui.gripper_data = {"width_mm": 105.0, "max_mm": 100.0, "fresh": True,
                                  "enabled": True, "fault": False, "busy": False}
        self.gui._gripper_step(1)
        self.assertEqual(self.gui.bridge.commands, [])

    def test_max_button_requires_confirmation_and_sends_max_command(self):
        self.gui.gripper_data = {"width_mm": 20.0, "max_mm": 100.0,
                                  "fresh": True, "enabled": True,
                                  "fault": False, "busy": False}
        with patch("hold_app.messagebox.askyesno", return_value=True):
            self.gui._gripper_max()
        self.assertEqual(self.gui.bridge.commands[0]["cmd"], "gripper_max")
        self.assertTrue(self.gui.bridge.commands[0]["clearance_confirmed"])
        self.assertTrue(self.gui.gripper_pending)

    def test_gripper_range_is_queried_before_buttons_enable(self):
        status = {"width_mm": 24.4, "max_mm": None, "fresh": True,
                  "enabled": True, "homed": False, "fault": False,
                  "busy": False, "force_n": 0.1}
        self.gui._event({"type": "telemetry", "fresh": True, "error": 0,
                         "moveit": True, "arm_jog_ready": True,
                         "controller_active": False, "velocity": [0.0] * 8,
                         "p": [0.0, 0.0, 0.0], "q": [0.0, 0.0, 0.0, 1.0],
                         "gripper": status})
        self.assertEqual(self.gui.bridge.commands[0]["cmd"], "gripper_max_preview")
        self.assertEqual(str(self.gui.max_button["state"]), "disabled")
        self.assertEqual(str(self.gui.gripper_buttons[1]["state"]), "normal")
        self.gui._event({"type": "gripper", "state": "max_preview", "max_mm": 100.0})
        status["max_mm"] = 100.0
        self.gui._event({"type": "telemetry", "fresh": True, "error": 0,
                         "moveit": True, "arm_jog_ready": True,
                         "controller_active": False, "velocity": [0.0] * 8,
                         "p": [0.0, 0.0, 0.0], "q": [0.0, 0.0, 0.0, 1.0],
                         "gripper": status})
        self.assertEqual(str(self.gui.gripper_buttons[1]["state"]), "normal")


if __name__ == "__main__":
    unittest.main()
