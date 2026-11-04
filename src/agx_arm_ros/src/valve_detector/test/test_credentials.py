import json
from unittest.mock import patch

import pytest
from valve_detector.credentials import read_chassis_credentials, CredentialError


def fixture_file(tmp_path, name='fallback.json', mode=0o600, data=None):
    path=tmp_path/name
    path.write_text(json.dumps(data if data is not None else {'username':'fixture-user','password':'fixture-secret-value'}))
    path.chmod(mode);return path


@pytest.mark.parametrize('permissions',[0o644,0o666,0o400])
def test_fallback_rejects_non_private_permissions(tmp_path,permissions):
    with pytest.raises(CredentialError) as error:
        read_chassis_credentials(fixture_file(tmp_path,mode=permissions),environ={})
    assert 'fixture-secret-value' not in str(error.value)


def test_owner_and_missing_fields_are_sanitized(tmp_path):
    path=fixture_file(tmp_path)
    with patch('valve_detector.credentials.os.getuid',return_value=-1):
        with pytest.raises(CredentialError):read_chassis_credentials(path,environ={})
    path=fixture_file(tmp_path,data={'password':'fixture-secret-value'})
    with pytest.raises(CredentialError) as error:read_chassis_credentials(path,environ={})
    assert 'fixture-secret-value' not in str(error.value)


@pytest.mark.parametrize('permissions',[0o400,0o600])
def test_systemd_directory_takes_precedence(tmp_path,permissions):
    fixture_file(tmp_path,'agx-chassis',permissions)
    fallback=fixture_file(tmp_path,'fallback.json',data={'username':'other','password':'other'})
    result=read_chassis_credentials(fallback,environ={'CREDENTIALS_DIRECTORY':str(tmp_path)})
    assert result['username']=='fixture-user'


def test_unavailable_systemd_never_silently_falls_back(tmp_path):
    fallback=fixture_file(tmp_path)
    with pytest.raises(CredentialError):
        read_chassis_credentials(fallback,environ={'CREDENTIALS_DIRECTORY':str(tmp_path)})
    assert read_chassis_credentials(fallback,environ={})['username']=='fixture-user'


def test_symlink_rejected(tmp_path):
    path=fixture_file(tmp_path);link=tmp_path/'link';link.symlink_to(path)
    with pytest.raises(CredentialError):read_chassis_credentials(link,environ={})
