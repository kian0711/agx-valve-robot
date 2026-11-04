"""Default console access without credentials; hardware adapters are mocked."""
import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

from agx_studio_common.mode import Mode
from agx_studio_common.web_security import WebSecurity
from valve_detector.web_camera_valve import ValveWebNode
from test_web_security import web, request_http


@pytest.fixture
def passwordless(web):
    fake, root = web
    fake.security = WebSecurity(fake.mode, fake.server.server_port, 12345,
                               root / 'missing-token', fake.security.audit, Mock())
    return fake, root


def test_default_needs_no_token_cookie_or_expiry(tmp_path, monkeypatch):
    logger = Mock()
    security = WebSecurity(Mode(), 8082, 8083, tmp_path / 'missing', Mock(), logger)
    for headers in ({}, {'Cookie': 'AGXStudioSession=expired'},
                    {'Authorization': 'Bearer obsolete'}):
        assert security.authenticate(headers) == 'local-console'
        assert security.session_headers(headers) == []
    monkeypatch.setattr('agx_studio_common.web_security.time.monotonic', lambda: 10**12)
    assert security.authenticate({}) == 'local-console'
    assert security.login_cookie({}) is None
    logger.error.assert_not_called()


def test_http_read_and_fake_control_work_without_login(passwordless):
    fake, _ = passwordless
    code, headers, _ = request_http(fake, 'GET', '/api/status', auth=False)
    assert code == 200
    assert not any('Session' in key for key in headers)
    assert request_http(fake, 'POST', '/api/arm', {'cmd': 'stop'}, auth=False)[0] == 200
    fake.arm.submit.assert_called_once()
    assert request_http(fake, 'POST', '/api/arm', {'cmd': 'stop'}, auth=False,
                        extra={'Origin': 'http://unrelated.example'})[0] == 401
    assert fake.arm.submit.call_count == 1
    code, headers, _ = request_http(fake, 'POST', '/auth/login', auth=False)
    assert code == 200 and 'Set-Cookie' not in headers
    page = request_http(fake, 'GET', '/studio', auth=False)[2]
    assert b'"authentication_required": false' in page


def test_passwordless_websocket_retains_origin_check(passwordless):
    fake, _ = passwordless
    async def scenario():
        async with serve(lambda ws: ValveWebNode._control_socket(fake, ws),
                         '127.0.0.1', 0, origins=fake.security.allowed_origins,
                         process_request=fake.security.websocket_request) as server:
            url = f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/control'
            async with connect(url, origin=fake.origin) as ws:
                assert json.loads(await ws.recv())['type'] == 'control_ready'
            with pytest.raises(InvalidStatus):
                async with connect(url, origin='http://unrelated.example'):
                    pass
    asyncio.run(scenario())
    fake.arm.submit.assert_not_called()


def test_current_ip_passwordless_origin_and_control_url(tmp_path, monkeypatch):
    monkeypatch.setenv('AGX_PUBLIC_WEB_ORIGINS', 'http://192.168.137.98,http://nvidia.local')
    security = WebSecurity(Mode(), 8082, 8083, tmp_path / 'missing', Mock(), Mock())
    assert security.authenticate({'Origin': 'http://192.168.137.98'}, websocket=True)
    page = security.render_html('<html><head></head></html>').decode()
    assert 'http://192.168.137.98' in page
    assert '"authentication_required": false' in page
