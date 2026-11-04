"""Bootstrap and standalone status-client tests: temporary files, fake HTTP only."""
import ast
import importlib.util
import io
import json
from pathlib import Path
import urllib.request
from unittest.mock import Mock

import pytest
from valve_detector.web_security import read_web_token

ROOT=Path(__file__).resolve().parents[5]


def bootstrap():
    spec=importlib.util.spec_from_file_location('token_bootstrap_test',ROOT/'deploy/init_web_token.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_bootstrap_private_and_no_overwrite(tmp_path):
    module=bootstrap();path=tmp_path/'config/web-token'
    assert module.create_token(path)
    assert path.stat().st_mode & 0o777==0o600
    token=read_web_token(path);assert len(token)==43
    before=path.read_bytes();inode=path.stat().st_ino
    assert module.create_token(path) is False
    assert path.read_bytes()==before and path.stat().st_ino==inode
    link=tmp_path/'link';link.symlink_to(path)
    assert module.create_token(link) is False
    assert path.read_bytes()==before


def test_bootstrap_requires_explicit_user_flag(tmp_path,monkeypatch,capsys):
    module=bootstrap();monkeypatch.setattr(module.Path,'home',lambda:tmp_path)
    with pytest.raises(SystemExit) as error:module.main([])
    assert error.value.code==2 and not (tmp_path/'.config').exists()
    assert module.main(['--create'])==0
    path=tmp_path/'.config/agx-studio/web-token';token=path.read_text().strip()
    output=capsys.readouterr();assert token not in output.out and token not in output.err


def status_function(token_path):
    script=ROOT/'src/hrsnav/return_initial_pose.py'
    function=next(n for n in ast.parse(script.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='web_json')
    opener=Mock();opener.open.side_effect=lambda *a,**k:io.BytesIO(b'{"ok":true}')
    scope={'urllib':urllib,'json':json,'WEB':'http://127.0.0.1:8082','OPENER':opener,
           'read_web_token':lambda:read_web_token(token_path)}
    exec(compile(ast.Module(body=[function],type_ignores=[]),'status-client','exec'),scope)
    return scope['web_json'],opener


@pytest.mark.parametrize('endpoint',['/api/chassis/state','/api/arm/status'])
def test_status_client_sends_bearer_without_any_ros_node(tmp_path,endpoint):
    path=tmp_path/'web-token';path.write_text('fixture_'+32*'a');path.chmod(0o600)
    function,opener=status_function(path)
    assert function(endpoint)=={'ok':True}
    request=opener.open.call_args.args[0]
    assert request.full_url=='http://127.0.0.1:8082'+endpoint
    assert request.get_header('Authorization')=='Bearer '+path.read_text()
    assert opener.open.call_args.kwargs['timeout']==5


@pytest.mark.parametrize('state',['missing','permissions','symlink'])
def test_status_client_fails_before_http_when_token_unavailable(tmp_path,state):
    path=tmp_path/'web-token'
    if state!='missing':path.write_text('fixture_'+32*'a');path.chmod(0o644 if state=='permissions' else 0o600)
    if state=='symlink':
        link=tmp_path/'link';link.symlink_to(path);path=link
    function,opener=status_function(path)
    with pytest.raises(ValueError,match='Web token unavailable'):function('/api/chassis/state')
    opener.open.assert_not_called()
