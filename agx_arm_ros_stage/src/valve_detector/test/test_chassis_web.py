import unittest
import threading
from unittest.mock import Mock
from valve_detector.chassis_web import ChassisWeb, project_pcd


def response(data=None):
    return {'code': 0, 'data': data}


class ChassisTests(unittest.TestCase):
    def setUp(self):
        self.bridge = ChassisWeb()
        self.client = self.bridge.client = Mock()
        self.client.nav_state.return_value = response({'running': True, 'map_id': 2,
            'estop': {'available': True, 'active': False}})

    def test_target_cannot_use_other_map(self):
        with self.assertRaises(ValueError):
            self.bridge.command({'cmd': 'goto', 'map_id': 1, 'waypoint_id': 3})
        self.client.nav_goto_waypoint.assert_not_called()

    def test_target_requires_active_point(self):
        self.client.status_current_pose.return_value = response({'x': 0, 'y': 0})
        self.client.waypoints.return_value = response([{'id': 3, 'is_active': False}])
        with self.assertRaises(ValueError):
            self.bridge.command({'cmd': 'goto', 'map_id': 2, 'waypoint_id': 3})
        self.client.nav_goto_waypoint.assert_not_called()

    def test_target_requires_position_feedback(self):
        self.client.status_current_pose.return_value = response(None)
        with self.assertRaises(ValueError):
            self.bridge.command({'cmd': 'goto', 'map_id': 2, 'waypoint_id': 3})
        self.client.nav_goto_waypoint.assert_not_called()

    def test_stop_does_not_require_state_read(self):
        self.client.nav_state.side_effect = TimeoutError('offline')
        self.client.nav_stop_goto_waypoint.return_value = response()
        self.assertTrue(self.bridge.command({'cmd': 'stop'})['ok'])
        self.client.nav_state.assert_not_called()

    def test_state_does_not_wait_for_login_or_map_lock(self):
        self.client.status_current_pose.return_value = response(None)
        done = threading.Event()
        def read():
            self.bridge.state()
            done.set()
        with self.bridge.lock:
            worker = threading.Thread(target=read)
            worker.start()
            completed = done.wait(1)
        worker.join(2)
        self.assertTrue(completed, 'state read waited for the shared lock')

    def test_estop_blocks_navigation(self):
        self.client.nav_state.return_value = response({'estop': {'available': True, 'active': True}})
        with self.assertRaises(ValueError):
            self.bridge.command({'cmd': 'start', 'map_id': 2})
        self.client.nav_start.assert_not_called()

    def test_posture_does_not_run_mixed_task(self):
        self.client.nav_state.return_value = response({'running': False, 'estop': {'available': True, 'active': False}})
        self.client.tasks_current_run.return_value = response(None)
        self.client.tasks.return_value = response({'tasks': [{'id': 5, 'program': {'blocks': {'blocks': [
            {'type': 'robot_stand', 'next': {'block': {'type': 'nav_to_waypoint_adv'}}}]}}}]})
        with self.assertRaises(ValueError):
            self.bridge.command({'cmd': 'posture', 'posture': 'stand'})
        self.client.task_run.assert_not_called()

    def test_pcd_projection_uses_real_coordinates(self):
        import numpy as np
        import cv2
        raw = (b'FIELDS x y z\nSIZE 4 4 4\nTYPE F F F\nCOUNT 1 1 1\nPOINTS 2\nDATA binary\n'
               + np.array([[10, 20, 0], [12, 23, 1]], dtype='<f4').tobytes())
        image, view = project_pcd(raw)
        self.assertEqual(view['min_x'], 10)
        self.assertEqual(view['max_y'], 23)
        self.assertGreater(view['scale'], 0)
        decoded = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(decoded.shape, (1000, 1000, 3))


if __name__ == '__main__': unittest.main()
