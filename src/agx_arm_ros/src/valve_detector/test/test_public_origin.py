import json
from unittest.mock import Mock
import pytest
from agx_studio_common.mode import Mode
from agx_studio_common.web_security import WebSecurity


def security(tmp_path):
    p=tmp_path/'token';p.write_text('fixture_'+'x'*32);p.chmod(0o600)
    return WebSecurity(Mode(),8082,8083,p,Mock(),Mock(),require_login=True)


def test_public_origin_preserves_auth_and_explicit_origin_checks(monkeypatch,tmp_path):
    monkeypatch.setenv('AGX_PUBLIC_WEB_ORIGIN','http://192.168.10.45')
    s=security(tmp_path)
    assert s.public_control_port==80
    assert s.authenticate({'Origin':'http://192.168.10.45'},method='POST') is None
    headers={'Origin':'http://192.168.10.45','Authorization':'Bearer fixture_'+'x'*32}
    assert s.authenticate(headers,websocket=True)
    assert s.login_cookie(headers)
    headers['Origin']='http://other.example'
    assert s.authenticate(headers,websocket=True) is None
    assert s.authenticate({'Host':'192.168.10.45','X-Forwarded-Host':'192.168.10.45'},websocket=True) is None
    page=s.render_html('<html><head></head></html>').decode()
    assert '"control_port": 8083' in page
    assert '"public_origins": ["http://192.168.10.45"]' in page
    assert 'fixture_' not in page


def test_default_tunnel_access_remains(monkeypatch,tmp_path):
    monkeypatch.delenv('AGX_PUBLIC_WEB_ORIGIN',raising=False)
    s=security(tmp_path)
    assert s.public_control_port==8083
    assert s.allowed_origins==('http://127.0.0.1:8082','http://localhost:8082')


@pytest.mark.parametrize('origin',['*','http://host/path','http://user:password@host','ftp://host','http://host?x=1','http://host:99999'])
def test_invalid_public_origin_rejected(monkeypatch,tmp_path,origin):
    monkeypatch.setenv('AGX_PUBLIC_WEB_ORIGIN',origin)
    with pytest.raises(ValueError):security(tmp_path)


@pytest.mark.parametrize('origin', ['http://172.16.1.238','http://172.16.1.238:18080','https://robot.example'])
def test_final_network_origin_is_explicit_and_token_stays_private(monkeypatch,tmp_path,origin):
    monkeypatch.setenv('AGX_PUBLIC_WEB_ORIGINS',origin)
    s=security(tmp_path)
    assert s.authenticate({'Origin':origin,'Authorization':'Bearer fixture_'+'x'*32},websocket=True)
    assert s.authenticate({'Origin':'http://attacker.example','Authorization':'Bearer fixture_'+'x'*32},websocket=True) is None
    page=s.render_html('<html><head></head></html>').decode()
    assert origin in page
    assert 'fixture_' not in page
    assert '"control_port": 8083' in page


def test_multiple_public_origins_keep_independent_client_ports(monkeypatch,tmp_path):
    monkeypatch.setenv('AGX_PUBLIC_WEB_ORIGINS','http://172.16.1.238,http://172.16.1.238:18080')
    s=security(tmp_path)
    assert s.public_origins==('http://172.16.1.238','http://172.16.1.238:18080')
    assert 'http://127.0.0.1:8082' in s.allowed_origins
