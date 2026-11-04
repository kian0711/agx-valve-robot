import asyncio
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from agx_chassis_bridge.chassis_direction import ChassisDirection, HOLD_LEASE_SECONDS, MAX_HOLD_SECONDS
from agx_chassis_bridge.chassis_web import ChassisWeb


class FakeNavClient:
    def __init__(self, url, timeout):
        self.token = None

    def login(self, username, password):
        if (username, password) != ('test-user', 'test-password'):
            raise ValueError('unexpected credentials')
        self.token = 'test-session'

    def nav_state(self):
        return {'code': 0, 'data': {'running': False}}


class ChassisAutoConnectTests(unittest.TestCase):
    def test_auto_login_uses_private_file_after_service_start(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'login.json'
            path.write_text(json.dumps({'username': 'test-user', 'password': 'test-password'}))
            chassis = ChassisWeb(factory=FakeNavClient)
            chassis.start_auto_login(str(path))
            try:
                deadline = time.monotonic() + 2
                while chassis.client is None and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertEqual(chassis.client.token, 'test-session')
            finally:
                chassis.stop_auto_login()

    def test_direction_lease_survives_brief_jitter_and_stops_on_loss(self):
        now = time.monotonic()
        job = {'cancel': threading.Event(), 'seen': now - 1.0, 'started': now - 2.0}
        self.assertTrue(ChassisDirection.alive(job, now))
        job['seen'] = now - HOLD_LEASE_SECONDS - .01
        self.assertFalse(ChassisDirection.alive(job, now))
        job['seen'] = now
        job['started'] = now - MAX_HOLD_SECONDS - .01
        self.assertFalse(ChassisDirection.alive(job, now))

    def test_realtime_socket_routes_hold_and_stops_on_disconnect(self):
        from agx_studio_web.web_camera_valve import ValveWebNode

        class FakeSocket:
            request = SimpleNamespace(headers={})
            remote_address = ('127.0.0.1', 1234)

            def __init__(self):
                self.sent = []

            async def send(self, raw):
                self.sent.append(json.loads(raw))

            async def __aiter__(self):
                for cmd in ('chassis_start', 'chassis_pulse'):
                    yield json.dumps({'cmd': cmd, 'client': 'browser', 'seq': 1,
                                      'direction': 'forward', 'linear': .2, 'angular': .2})

        security = SimpleNamespace(authenticate=lambda *args, **kwargs: 'session', audit=Mock())
        node = SimpleNamespace(security=security, chassis_direction=Mock(), arm=Mock())
        socket = FakeSocket()
        asyncio.run(ValveWebNode._control_socket(node, socket))
        actions = [call.args[0]['action'] for call in node.chassis_direction.command.call_args_list]
        self.assertEqual(actions, ['start', 'pulse', 'stop'])
        node.arm.submit.assert_not_called()
        self.assertIn({'ok': True, 'seq': 1, 'cmd': 'chassis_start'}, socket.sent)

class ChassisArmGateTests(unittest.TestCase):
    def test_manual_steering_ignores_arm_home_but_rejects_arm_motion(self):
        from unittest.mock import patch

        client = SimpleNamespace(
            nav_state=lambda: {'code': 0, 'data': {'estop': {'available': True, 'active': False}, 'running': False}},
            tasks_current_run=lambda: {'code': 0, 'data': None},
        )
        arm = SimpleNamespace(workflow_sample=lambda: {'fresh': True, 'error': 0, 'busy': False},
                              teach_active=False, teach_pending=False,
                              saved_pose_active=False, xyz_active=False)
        node = SimpleNamespace(chassis=SimpleNamespace(client=client), arm=arm,
                               dog_ops=SimpleNamespace(manual_chassis_guard=Mock()),
                               workflow=SimpleNamespace(navigation_guard=Mock()))
        direction = ChassisDirection(node)
        with patch('agx_studio_common.boot_gate.require_boot_home', side_effect=ValueError('awaiting arm home')):
            direction._guard({'chassis_client': client})
        arm.workflow_sample = lambda: {'fresh': True, 'error': 0, 'busy': True}
        with self.assertRaisesRegex(ValueError, '机械臂'):
            direction._guard({'chassis_client': client})
