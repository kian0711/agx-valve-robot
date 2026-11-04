"""Exercise the actual HTTP handler with a fake motor and no ROS/CAN startup."""
import ast
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from unittest.mock import Mock


def request(command):
    tree = ast.parse((Path(__file__).parents[1] / 'hm_motor_control/node.py').read_text())
    handler = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == 'Handler')
    motor = Mock()
    motor.snapshot.return_value = {'connected': True}
    scope = {'motor': motor, 'json': json, 'BaseHTTPRequestHandler': BaseHTTPRequestHandler}
    exec(compile(ast.Module(body=[handler], type_ignores=[]), 'actual-motor-http-handler', 'exec'), scope)
    server = ThreadingHTTPServer(('127.0.0.1', 0), scope['Handler'])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=2)
        conn.request('POST', '/command', json.dumps({'cmd': command, 'client': 'fixture'}),
                     {'Content-Type': 'application/json'})
        response = conn.getresponse()
        status, body = response.status, json.load(response)
        conn.close()
        return status, body, motor
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_heartbeat_ack_does_not_copy_full_status_or_event_log():
    status, body, motor = request('heartbeat')
    assert status == 200 and body == {'ok': True}
    motor.action.assert_called_once_with({'cmd': 'heartbeat', 'client': 'fixture'})
    motor.snapshot.assert_not_called()


def test_normal_commands_still_return_state_for_immediate_ownership():
    status, body, motor = request('enable')
    assert status == 200 and body['data'] == {'connected': True}
    motor.snapshot.assert_called_once_with()
