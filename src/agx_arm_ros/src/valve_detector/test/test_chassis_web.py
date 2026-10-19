import unittest
import threading
from unittest.mock import Mock
from valve_detector.chassis_web import ChassisWeb, project_pcd


def response(data=None):
    return {'code': 0, 'data': data}


class ChassisTests(unittest.TestCase):
    def test_relocalization_uses_confirmed_point_and_restores_map(self):
        self.client.nav_state.return_value = response({'running':False,'nav_serial':{'active':False},
            'estop':{'available':True,'active':False}})
        pose = dict(x=2.5,y=-2.6,z=0,roll=0,pitch=0,yaw=-1.3)
        old = dict.fromkeys(pose,0)
        self.client.waypoints.return_value = response([{'id':68,'point':pose}])
        self.client.maps_get.side_effect = [response({'preset_start_point':old}),
            response({'preset_start_point':pose}),response({'preset_start_point':old})]
        self.client.maps_update.return_value = response()
        self.client.nav_start.return_value = response()
        self.bridge.command({'cmd':'relocalize','map_id':7,'waypoint_id':68,'pose_confirmed':True})
        import json
        calls=self.client.maps_update.call_args_list
        self.assertEqual(json.loads(calls[0].kwargs['preset_start_point']),pose)
        self.assertEqual(json.loads(calls[1].kwargs['preset_start_point']),old)
        self.client.nav_start.assert_called_once_with(7)
        self.client.nav_goto_waypoint.assert_not_called()

    def test_relocalization_requires_actual_pose_confirmation(self):
        with self.assertRaisesRegex(ValueError,'现场确认'):
            self.bridge.command({'cmd':'relocalize','map_id':7,'waypoint_id':68})
        self.client.nav_start.assert_not_called()

    def test_relocalization_blocks_active_waypoint_motion(self):
        self.client.nav_state.return_value = response({'nav_serial':{'active':True},
            'estop':{'available':True,'active':False}})
        with self.assertRaisesRegex(ValueError,'停止路点'):
            self.bridge.command({'cmd':'relocalize','map_id':7,'waypoint_id':68,'pose_confirmed':True})
        self.client.maps_update.assert_not_called()

    def setUp(self):
        self.bridge = ChassisWeb()
        self.bridge.localization = None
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

    def test_invalid_slam_cannot_refresh_cached_pose(self):
        self.bridge.localization = Mock()
        self.bridge.localization.snapshot.return_value = {'valid':False,'source_time':100,'reason':'SLAM NaN'}
        self.client.status_current_pose.return_value = response({'time':999,'x':2.2,'y':.1})
        self.assertIsNone(self.bridge.state()['pose'])
        with self.assertRaisesRegex(ValueError,'SLAM NaN'):
            self.bridge.command({'cmd':'goto','map_id':2,'waypoint_id':3})
        self.client.nav_goto_waypoint.assert_not_called()

    def test_pose_uses_tf_source_stamp_not_http_timestamp(self):
        self.bridge.localization = Mock()
        self.bridge.localization.snapshot.return_value = {'valid':True,'source_time':100,'reason':''}
        self.client.status_current_pose.return_value = response({'time':999,'x':2.2,'y':.1})
        self.assertEqual(self.bridge.state()['pose']['time'],100)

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
