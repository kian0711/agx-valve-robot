"""Press/release ordering tests; all planning and stop operations are doubles."""
import queue
import threading
import unittest
from valve_detector.web_arm import WebArm


class InputDouble:
    submit = WebArm.submit
    process = WebArm.process
    cancel_sequence = WebArm.cancel_sequence
    sequence_cancelled = WebArm.sequence_cancelled

    def __init__(self):
        self.inbox = queue.Queue(maxsize=100)
        self._input_lock = threading.Lock()
        self._cancelled_sequences = {}
        self.owner = None
        self.workflow_owner = None
        self.workflow_stop_reason = None
        self.hold_seq = None
        self.hold_active = False
        self.busy = None
        self.teach_active = self.teach_pending = False
        self.arm_action_active = self.gripper_action_active = False
        self.starts = []
        self.stops = []
        self.heartbeats = []
        self.events = []

    def start_hold(self, data):
        self.starts.append(data['seq'])
        self.hold_seq = data['seq']
        self.hold_active = True

    def start_joint(self, data, preview=False): self.start_hold(data)
    def start_continuous(self, data): self.start_hold(data)
    def hold_heartbeat(self, data): self.heartbeats.append(data['seq'])
    def receive(self, message): self.events.append(message)
    def pump(self): pass
    def _stop(self, message):
        self.stops.append(self.hold_seq)
        self.hold_active = False
        self.busy = None


def command(cmd, seq):
    return {'cmd':cmd,'client':'operator-a','seq':seq,'axis':0,'direction':1,'joint':'joint1','joint_step_deg':1.,'release_protocol':3}


class PressReleaseTests(unittest.TestCase):
    def test_old_page_cannot_start_motion(self):
        n = InputDouble()
        data = command('jog_start',1)
        del data['release_protocol']
        with self.assertRaises(ValueError):
            n.submit(data)
        self.assertTrue(n.inbox.empty())

    def test_late_start_after_release_is_rejected(self):
        for start in ('jog_start','joint_start'):
            n = InputDouble()
            n.submit(command('jog_stop',1))
            n.submit(command(start,1))
            n.process()
            self.assertEqual(n.starts,[])
            self.assertFalse(n.hold_active)

    def test_release_cancels_a_start_still_in_queue(self):
        n = InputDouble()
        n.submit(command('jog_start',1))
        n.submit(command('jog_stop',1))
        n.process()
        self.assertEqual(n.starts,[])

    def test_release_stops_current_press(self):
        n = InputDouble()
        n.submit(command('joint_start',1)); n.process()
        n.submit(command('jog_stop',1)); n.process()
        self.assertEqual(n.starts,[1])
        self.assertEqual(n.stops,[1])
        self.assertFalse(n.hold_active)

    def test_old_release_retry_cannot_stop_new_press(self):
        n = InputDouble()
        n.submit(command('jog_stop',1)); n.process()
        n.submit(command('jog_start',2)); n.process()
        n.submit(command('jog_stop',1)); n.process()
        self.assertTrue(n.hold_active)
        self.assertEqual(n.stops,[])

    def test_cancelled_heartbeat_cannot_revive_press(self):
        n = InputDouble()
        n.submit(command('jog_stop',1)); n.process()
        n.owner = 'operator-a'
        n.submit(command('jog_heartbeat',1)); n.process()
        self.assertEqual(n.heartbeats,[])

    def test_cancelled_plan_cannot_execute(self):
        n = InputDouble()
        n.owner = 'operator-a'
        n.cancel_sequence('operator-a',1)
        with self.assertRaises(ValueError):
            WebArm._check_execution_start(n,1)


if __name__ == '__main__':
    unittest.main()
