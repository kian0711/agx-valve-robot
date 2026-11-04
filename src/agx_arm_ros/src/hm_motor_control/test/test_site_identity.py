"""Identity checks run against fake sysfs and fake sockets only."""
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
import pytest
from hm_motor_control.site_config import load_hm_site
from hm_motor_control.controller import SocketCAN


@pytest.mark.parametrize('mode', ['production', 'debug'])
@pytest.mark.parametrize('field', ['vid', 'pid', 'dev'])
def test_identity_mismatch_never_opens_socket(mode, field, monkeypatch):
    monkeypatch.setenv('AGX_MODE', mode)
    site = load_hm_site()
    values = {'idVendor': site.usb_vid, 'idProduct': site.usb_pid, 'dev_id': str(site.dev_id)}
    values[{'vid': 'idVendor', 'pid': 'idProduct', 'dev': 'dev_id'}[field]] = 'ffff' if field != 'dev' else '0'
    monkeypatch.setattr(Path, 'resolve', lambda self: self)
    monkeypatch.setattr(Path, 'read_text', lambda self, **kwargs: values[self.name])
    factory = Mock()
    monkeypatch.setattr('hm_motor_control.controller.socket.socket', factory)
    with pytest.raises(ValueError, match='identity mismatch'):
        SocketCAN(site.channel, 0, policy=site)
    factory.assert_not_called()


def test_default_identity_and_no_guard_disable(monkeypatch):
    site = load_hm_site()
    assert (site.channel, site.usb_vid, site.usb_pid, site.dev_id) == ('can2', '0c72', '0011', 1)
    factory = Mock()
    monkeypatch.setattr('hm_motor_control.controller.socket.socket', factory)
    with pytest.raises(ValueError):
        SocketCAN(site.arm_channel, 0, policy=site)
    with pytest.raises(ValueError):
        replace(site, channel=site.arm_channel).validate()
    factory.assert_not_called()


def test_ui_uses_configured_channel_and_preserves_default():
    from hm_motor_control.site_config import render_site_ui
    from hm_motor_control.ui import HTML
    site = load_hm_site()
    assert render_site_ui(HTML, site) == HTML
    changed = render_site_ui(HTML, replace(site, channel='can7', arm_channel='can8'))
    assert "channel:'can7'" in changed
    assert "channel:'can2'" not in changed
    assert '机械臂 can8' in changed
