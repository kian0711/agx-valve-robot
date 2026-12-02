"""Real temporary HTTP/WS sockets, fake arm/OS/network adapters only."""
import asyncio
import http.client
import json
from pathlib import Path
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from valve_detector.mode import Mode
from valve_detector.web_security import WebSecurity, AuditLog, Diagnostics
from valve_detector.web_camera_valve import ValveWebNode, StudioHTTPServer

TOKEN = 'test_fixture_' + 'a'*32


@pytest.fixture(params=['production', 'debug'])
def web(tmp_path, request, monkeypatch):
    monkeypatch.setattr('valve_detector.web_camera_valve.motor_request',
        Mock(return_value=b'<!doctype html><html><head></head><body>fake motor</body></html>'))
    mode = Mode() if request.param == 'production' else Mode(
        'debug', '0.0.0.0', ('http://allowed.example',), 'debug', True)
    arm = NS(submit=Mock(), recovery_active=False, effector_type="agx_gripper",
             snapshot=Mock(return_value={"telemetry":{"fresh":True,"error":0},"boot_home":{"ready":True}}))
    fake = NS(mode=mode, arm=arm, _closing=False,
        _preview_budget=NS(snapshot=lambda: {"max_hz":10,"accepted":1,"dropped":0}),
        chassis_direction=NS(snapshot=lambda: {'active':False}), workflow=NS(active=False),
        chassis=NS(login=Mock(return_value={'ok':True}), command=Mock(return_value={'ok':True})),
        dog_ops=NS(get=Mock(return_value={}), post=Mock(return_value={})),
        _arm_commands=Mock(), _status=lambda: {'ok':True},
        jetson_network=NS(scan=Mock(return_value={'ok':True}), connect=Mock(return_value={'ok':True})))
    server = StudioHTTPServer(('127.0.0.1', 0), ValveWebNode._handler(fake))
    token_file = tmp_path/'web-token';token_file.write_text(TOKEN);token_file.chmod(0o600)
    audit = AuditLog(tmp_path/'audit.log', mode.mode)
    fake.audit_done = threading.Event()
    original_record = audit.record
    def recording(*args):
        try: original_record(*args)
        finally: fake.audit_done.set()
    audit.record = recording
    fake.security = WebSecurity(mode, server.server_port, 12345, token_file, audit, Mock(), require_login=True)
    fake.origin = fake.security.allowed_origins[0]
    runner = Mock(return_value=NS(stdout='active\n', returncode=0))
    fake.diagnostics = Diagnostics(fake.security,
        lambda: {'camera':1, 'password':'fixture-secret-value', 'nested':{'token':'hidden'}}, runner)
    fake.server = server
    thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
    yield fake, tmp_path
    server.shutdown();server.server_close();thread.join(2);audit.close()


def request_http(fake, method, path, body=None, auth=True, origin=True, extra=None):
    headers = {}
    if method == 'POST': fake.audit_done.clear()
    if auth:headers['Authorization']='Bearer '+TOKEN
    if origin:headers['Origin']=fake.origin
    if body is not None:headers['Content-Type']='application/json'
    headers.update(extra or {})
    c=http.client.HTTPConnection('127.0.0.1',fake.server.server_port,timeout=3)
    try:
        c.request(method,path,body=json.dumps(body) if body is not None else None,headers=headers)
        response=c.getresponse(); raw=response.read()
        if method=='POST' and path!='/auth/login': assert fake.audit_done.wait(3)
        return response.status,dict(response.getheaders()),raw
    finally:c.close()


def test_no_token_post_and_get_never_forward(web):
    fake,_=web
    assert request_http(fake,'POST','/api/arm',{'cmd':'stop'},auth=False)[0]==401
    assert request_http(fake,'GET','/api/hm-motor/status',auth=False)[0]==401
    assert request_http(fake,'POST','/api/hm-motor/command',{'cmd':'zero'},auth=False)[0]==401
    assert request_http(fake,'POST','/api/chassis/login',{'username':'u','password':'secret'},auth=False)[0]==401
    fake.arm.submit.assert_not_called();fake.chassis.login.assert_not_called()


def test_valid_bearer_forwards_to_fake_arm(web):
    fake,_=web
    code,_,raw=request_http(fake,'POST','/api/arm',{'cmd':'stop'},origin=False)
    assert code==200 and json.loads(raw)['ok']
    fake.arm.submit.assert_called_once_with({'cmd':'stop'})
    code,_,_=request_http(fake,'POST','/api/arm',{'cmd':'stop'},extra={'Origin':'http://evil.example'})
    assert code==401
    assert fake.arm.submit.call_count==1


def test_cookie_requires_origin_for_post(web):
    fake,_=web
    code,headers,_=request_http(fake,'POST','/auth/login')
    assert code==200
    cookie=headers['Set-Cookie'];assert 'HttpOnly' in cookie and 'SameSite=Strict' in cookie
    extra={'Cookie':cookie.split(';')[0]}
    assert request_http(fake,'POST','/api/arm',{'cmd':'stop'},auth=False,extra=extra)[0]==200
    assert request_http(fake,'POST','/api/arm',{'cmd':'stop'},auth=False,origin=False,extra=extra)[0]==401
    assert request_http(fake,'GET','/api/status',auth=False,origin=False,extra=extra)[0]==200


def test_diag_actual_http_routes(web):
    fake,_=web
    expected=404 if fake.mode.mode=='production' else 401
    assert request_http(fake,'GET','/api/diag/params',auth=False)[0]==expected
    status,_,raw=request_http(fake,'GET','/api/diag/params')
    if fake.mode.mode=='production':assert status==404;return
    assert status==200 and b'fixture-secret-value' not in raw and b'hidden' not in raw
    assert request_http(fake,'GET','/api/diag/status')[0]==200
    assert request_http(fake,'GET','/api/diag/logs?unit=ssh.service')[0]==400
    assert request_http(fake,'GET','/api/diag/logs?unit=agx-web.service&lines=501')[0]==400
    fake.diagnostics.runner.return_value=NS(returncode=0,stdout=json.dumps({'MESSAGE':'password=fixture-secret-value'})+'\n'+json.dumps({'MESSAGE':TOKEN}))
    status,_,raw=request_http(fake,'GET','/api/diag/logs?unit=agx-web.service&lines=2')
    assert status==200 and TOKEN.encode() not in raw and b'fixture-secret-value' not in raw


@pytest.mark.parametrize('action', ['scan', 'connect'])
def test_wifi_changes_in_both_modes_require_authentication_origin_and_audit(web, action):
    fake, root = web
    route = '/api/jetson-network/' + action
    body = {'interface': 'wlan0'}
    if action == 'connect':
        body.update(ssid='fixture-network', password='fixture-wifi-secret')
    adapter = getattr(fake.jetson_network, action)
    assert request_http(fake, 'POST', route, body, auth=False)[0] == 401
    assert request_http(fake, 'POST', route, body,
                        extra={'Origin': 'http://evil.example'})[0] == 401
    adapter.assert_not_called()
    status, _, raw = request_http(fake, 'POST', route, body)
    assert status == 200 and json.loads(raw)['ok']
    adapter.assert_called_once_with('wlan0' if action == 'scan' else body)
    audit = (root / 'audit.log').read_text()
    assert any(row['interface'] == route and row['result']['ok']
               for row in map(json.loads, audit.splitlines()))
    assert 'fixture-wifi-secret' not in audit and TOKEN not in audit


def test_audit_contains_no_password_or_raw_session_token(web):
    fake,root=web
    request_http(fake,'POST','/api/chassis/login',{'username':'u','password':'fixture-secret-value'})
    raw=(root/'audit.log').read_text()
    assert TOKEN not in raw and 'fixture-secret-value' not in raw
    entry=json.loads(raw.splitlines()[0]);assert entry['mode']==fake.mode.mode
    assert entry['source_ip']=='127.0.0.1' and entry['time'][-6] in ('+','-')


@pytest.mark.parametrize('transport_auth', ['bearer', 'cookie'])
def test_ws_auth_origin_and_disconnect_stop(web, transport_auth):
    fake,root=web
    async def scenario():
        handler=lambda ws: ValveWebNode._control_socket(fake,ws)
        async with serve(handler,'127.0.0.1',0,origins=fake.security.allowed_origins,
                         process_request=fake.security.websocket_request) as server:
            port=server.sockets[0].getsockname()[1];url=f'ws://127.0.0.1:{port}/control'
            for origin,headers in [(fake.origin,{}),('http://evil.example',{'Authorization':'Bearer '+TOKEN})]:
                with pytest.raises(InvalidStatus):
                    async with connect(url,origin=origin,additional_headers=headers):pass
            fake.arm.submit.assert_not_called()
            headers={'Authorization':'Bearer '+TOKEN}
            if transport_auth=='cookie':
                status,reply,_=request_http(fake,'POST','/auth/login')
                assert status==200
                headers={'Cookie':reply['Set-Cookie'].split(';')[0]}
            ws = await connect(url,origin=fake.origin,additional_headers=headers)
            assert json.loads(await ws.recv())['type']=='control_ready'
            await ws.send(json.dumps({'cmd':'jog_start','client':'fixture','seq':1}))
            assert json.loads(await ws.recv())['ok']
            await ws.send(json.dumps({'cmd':'jog_heartbeat','client':'fixture','seq':1}))
            ws.transport.abort()
            await ws.wait_closed()
    asyncio.run(scenario())
    assert fake.arm.submit.call_args_list[-1].args[0]=={'cmd':'jog_stop','client':'fixture','seq':1}
    entries=[json.loads(line) for line in (root/'audit.log').read_text().splitlines()]
    assert len([e for e in entries if e['cmd']=='jog_start'])==1
    assert not any(e['cmd']=='jog_heartbeat' for e in entries)
    assert all(TOKEN not in json.dumps(e) for e in entries)


def test_html_banner_and_server_ws_config(web):
    fake,_=web
    status,_,raw=request_http(fake,'GET','/dog-ops',auth=False)
    assert status==200
    assert ('调试模式'.encode() in raw)==(fake.mode.mode=='debug')
    config=json.loads(raw.decode().split('window.AGX_CONFIG=',1)[1].split(';',1)[0])
    assert config['control_port']==12345 and config['public_origins']==[]
    assert b'window.agxControlUrl=' in raw and b':8083/control' not in raw
    _,_,studio=request_http(fake,'GET','/studio',auth=False)
    assert b'window.agxControlUrl()' in studio and b':8083/control' not in studio
    assert TOKEN.encode() not in raw
    for page in ['/network', '/hm-motor']:
        code,_,body=request_http(fake,'GET',page,auth=False)
        assert code==200
        assert ('调试模式'.encode() in body)==(fake.mode.mode=='debug')
        assert b'window.AGX_CONFIG=' in body


def test_bad_token_file_disables_all_auth(tmp_path):
    token=tmp_path/'token';token.write_text(TOKEN);token.chmod(0o644)
    logger=Mock();security=WebSecurity(Mode(),1,2,token,Mock(),logger,require_login=True)
    assert security.authenticate({'Authorization':'Bearer '+TOKEN}) is None
    logger.error.assert_called_once()
    token.unlink()  # Temporary test fixture, not a backup or device config.
    assert WebSecurity(Mode(),1,2,token,Mock(),logger,require_login=True).token is None


def test_ws_defensive_unauthorized_close_4401(tmp_path):
    fake=NS(security=Mock(),arm=Mock());fake.security.authenticate.return_value=None
    from unittest.mock import AsyncMock
    ws=NS(request=NS(headers={}),close=AsyncMock())
    asyncio.run(ValveWebNode._control_socket(fake,ws))
    ws.close.assert_awaited_once_with(code=4401,reason='Authentication required')
    fake.arm.submit.assert_not_called()


def test_binding_cannot_override_production():
    from valve_detector.web_security import binding_from_mode
    assert binding_from_mode(Mode(),'127.0.0.1',8082,8083)=='127.0.0.1'
    with pytest.raises(ValueError):binding_from_mode(Mode(),'0.0.0.0',8082,8083)
    debug=Mode(mode='debug',bind_address='0.0.0.0')
    assert binding_from_mode(debug,'0.0.0.0',8082,8090)=='0.0.0.0'
    with pytest.raises(ValueError):binding_from_mode(debug,'0.0.0.0',8082,8082)


def test_audit_rotates_with_private_permissions(tmp_path):
    path=tmp_path/'audit.log';audit=AuditLog(path,'debug');audit.handler.maxBytes=300
    try:
        for _ in range(12):audit.record('127.0.0.1','fixture-session','/api/arm',{'cmd':'stop'}, {'ok':True})
        files=[path]+list((tmp_path/'audit-archive').iterdir())
        assert sum(len(p.read_text().splitlines()) for p in files)==12
        for p in files:assert p.stat().st_mode & 0o777==0o600
    finally:audit.close()


def test_session_slides_but_absolute_limit_remains(tmp_path,monkeypatch):
    from valve_detector import web_security as module
    clock=[100.0];monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    p=tmp_path/'token';p.write_text(TOKEN);p.chmod(0o600)
    security=WebSecurity(Mode(),8082,8083,p,Mock(),Mock(),require_login=True)
    security.session_idle_seconds=10;security.session_absolute_seconds=20
    cookie=security.login_cookie({'Authorization':'Bearer '+TOKEN}).split(';')[0]
    headers={'Cookie':cookie,'Origin':'http://127.0.0.1:8082'}
    clock[0]=105;assert security.authenticate(headers,method='POST')
    clock[0]=111;assert security.authenticate(headers,method='POST')
    assert dict(security.session_headers(headers))['X-AGX-Session-Expires-In']=='9'
    clock[0]=120;assert security.authenticate(headers,method='POST') is None


def test_expired_cookie_never_authorizes_stop(web):
    import time
    fake,_=web
    status,headers,_=request_http(fake,'POST','/auth/login');assert status==200
    cookie=headers['Set-Cookie'].split(';')[0];session=cookie.split('=',1)[1]
    fake.security.sessions[session]['idle']=time.monotonic()-1
    status,_,_=request_http(fake,'POST','/api/arm',{'cmd':'stop'},auth=False,extra={'Cookie':cookie})
    assert status==401;fake.arm.submit.assert_not_called()
    assert request_http(fake,'POST','/api/arm',{'cmd':'stop'},auth=True)[0]==200


def test_http_auth_renews_cookie_and_reports_expiry(web):
    import time
    fake,_=web
    _,headers,_=request_http(fake,'POST','/auth/login')
    cookie=headers['Set-Cookie'].split(';')[0];session=cookie.split('=',1)[1]
    fake.security.sessions[session]['idle']=time.monotonic()+1
    status,headers,_=request_http(fake,'POST','/api/arm',{'cmd':'stop'},auth=False,extra={'Cookie':cookie})
    assert status==200 and int(headers['X-AGX-Session-Expires-In'])>=431998
    assert fake.security.sessions[session]['idle']>time.monotonic()+431998


def test_failed_logins_are_audited_and_limited_without_blocking_stop(web):
    fake,root=web
    for _ in range(5):
        assert request_http(fake,'POST','/auth/login',extra={'Authorization':'Bearer invalid-fixture-access'})[0]==401
    status,headers,_=request_http(fake,'POST','/auth/login',auth=False)
    assert status==429 and int(headers['Retry-After'])>0
    assert request_http(fake,'POST','/auth/login')[0]==429
    assert request_http(fake,'POST','/api/arm',{'cmd':'stop'})[0]==200
    fake.security.login_failures['127.0.0.1']['until']=0
    assert request_http(fake,'POST','/auth/login')[0]==200
    text=(root/'audit.log').read_text();entries=[json.loads(line) for line in text.splitlines()]
    logins=[e for e in entries if e['interface']=='/auth/login']
    assert len(logins)==8
    assert [e['result']['status'] for e in logins]==[401]*5+[429,429,200]
    assert TOKEN not in text and 'invalid-fixture-access' not in text


def test_ws_session_expiry_closes_and_stops_owned_control(web):
    import time
    fake,_=web
    _,headers,_=request_http(fake,'POST','/auth/login')
    cookie=headers['Set-Cookie'].split(';')[0];session=cookie.split('=',1)[1]
    async def scenario():
        async with serve(lambda ws:ValveWebNode._control_socket(fake,ws),
                         '127.0.0.1',0,origins=fake.security.allowed_origins,
                         process_request=fake.security.websocket_request) as server:
            url='ws://127.0.0.1:'+str(server.sockets[0].getsockname()[1])+'/control'
            ws=await connect(url,origin=fake.origin,additional_headers={'Cookie':cookie})
            await ws.recv();await ws.send(json.dumps({'cmd':'jog_start','client':'fixture','seq':1}))
            assert json.loads(await ws.recv())['ok']
            fake.security.sessions[session]['idle']=time.monotonic()-1
            await ws.send(json.dumps({'cmd':'jog_heartbeat','client':'fixture','seq':1}))
            await ws.wait_closed();assert ws.close_code==4401
    asyncio.run(scenario())
    assert fake.arm.submit.call_args_list[-1].args[0]['cmd']=='jog_stop'


def test_async_control_rejects_invalid_command_and_path(web):
    fake, _ = web
    async def scenario():
        async with serve(lambda ws: ValveWebNode._control_socket(fake, ws),
                         '127.0.0.1', 0, origins=fake.security.allowed_origins,
                         max_size=4096, ping_interval=10, ping_timeout=10,
                         process_request=fake.security.websocket_request) as server:
            base = 'ws://127.0.0.1:' + str(server.sockets[0].getsockname()[1])
            headers = {'Authorization': 'Bearer ' + TOKEN}
            with pytest.raises(InvalidStatus) as failure:
                async with connect(base + '/other', origin=fake.origin, additional_headers=headers):
                    pass
            assert failure.value.response.status_code == 404
            async with connect(base + '/control', origin=fake.origin, additional_headers=headers) as ws:
                assert json.loads(await ws.recv())['type'] == 'control_ready'
                await ws.send(json.dumps({'cmd': 'launch_driver', 'client': 'fixture', 'seq': 1}))
                result = json.loads(await ws.recv())
                assert result['ok'] is False
    asyncio.run(scenario())
    fake.arm.submit.assert_not_called()


def test_motion_recovery_route_still_authenticated_and_audited(web):
    fake, root = web
    path = '/api/dog-ops/recovery/start'
    body = {'site_safe': True, 'speed_deg_s': 9}
    assert request_http(fake, 'POST', path, body, auth=False)[0] == 401
    fake.dog_ops.post.assert_not_called()
    assert request_http(fake, 'POST', path, body)[0] == 200
    fake.dog_ops.post.assert_called_once_with('recovery/start', body)
    records = [json.loads(line) for line in (root / 'audit.log').read_text().splitlines()]
    assert any(r['session_id'].startswith('bearer-') and r['result']['ok'] for r in records)


def test_http_hold_fallback_is_authenticated_validated_and_audited(web):
    fake, root = web
    command = {'cmd': 'jog_start', 'client': 'fixture', 'seq': 1,
               'axis': 0, 'direction': 1, 'transport': 'http_hold',
               'release_protocol': 3, 'speed_mm_s': 5, 'speed_deg_s': 3}
    assert request_http(fake, 'POST', '/api/arm', command, auth=False)[0] == 401
    assert request_http(fake, 'POST', '/api/arm', command,
                        extra={'Origin': 'http://evil.example'})[0] == 401
    fake.arm.submit.assert_not_called()
    assert json.loads(request_http(fake, 'POST', '/api/arm', command)[2])['ok']
    fake.arm.submit.assert_called_once_with(command)
    for changes in [{'transport': 'other'}, {'release_protocol': 2},
                    {'client': ''}, {'seq': True}, {'seq': -1}]:
        result = request_http(fake, 'POST', '/api/arm', {**command, **changes})
        assert not json.loads(result[2])['ok']
    assert fake.arm.submit.call_count == 1
    entries = [json.loads(x) for x in (root/'audit.log').read_text().splitlines()]
    assert any(x['interface'] == '/api/arm' and x['result'].get('ok') for x in entries)


def test_explicit_planning_sync_requires_auth_and_keeps_audit(web):
    fake, root = web
    fake.request_planning_sync = Mock()
    command = {'cmd':'sync_planning'}
    assert request_http(fake,'POST','/api/arm',command,auth=False)[0] == 401
    fake.request_planning_sync.assert_not_called()
    assert json.loads(request_http(fake,'POST','/api/arm',command)[2])['ok']
    fake.request_planning_sync.assert_called_once_with()
    fake.arm.submit.assert_not_called()


def test_runtime_health_is_authenticated_and_read_only(web):
    fake,_=web
    assert request_http(fake,"GET","/api/runtime-health",auth=False)[0] == 401
    code,_,raw=request_http(fake,"GET","/api/runtime-health")
    assert code==200 and json.loads(raw)["feedback_fresh"] is True
    fake.arm.submit.assert_not_called()
    assert TOKEN.encode() not in raw
