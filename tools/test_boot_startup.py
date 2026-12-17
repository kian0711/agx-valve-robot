"""Offline startup tests: no service restart, CAN access or robot movement."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
ROOT=Path(__file__).resolve().parents[1]
def load(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'deploy/boot'/f'{name}.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
boot=load('startup_values');address=load('wait_local_address')

@pytest.fixture
def readers(monkeypatch):
    from agx_studio_common import mode,site_config,speed_limits
    mode_read=Mock(return_value=NS(mode='production',log_level='info'))
    site_read=Mock(return_value=NS(arm_can_port='can0',arm_type='nero',effector_type='agx_gripper',fw_version='v120',camera_serial='test_serial',camera_product='test_product'))
    speed_read=Mock(return_value=30.)
    monkeypatch.setattr(mode,'load_mode',mode_read);monkeypatch.setattr(site_config,'load_site',site_read);monkeypatch.setattr(speed_limits,'driver_speed',speed_read)
    return mode_read,site_read,speed_read

def test_default_does_not_read_unrelated_device_configuration(readers):
    assert boot.values('default')==['production','info']
    readers[0].assert_called_once();readers[1].assert_not_called();readers[2].assert_not_called()

def test_driver_reads_site_once_and_uses_speed_guard(readers):
    assert boot.values('driver')==['production','info','can0','nero','agx_gripper','v120','30']
    for f in readers:f.assert_called_once()

def test_camera_never_reads_driver_speed(readers):
    assert boot.values('camera')==['production','info','test_serial','test_product']
    readers[1].assert_called_once();readers[2].assert_not_called()

def test_logging_fallback_does_not_bypass_driver_speed_rejection(readers,capsys):
    readers[0].side_effect=ValueError('sensitive-mode-value')
    assert boot.values('default')==['production','info']
    readers[2].side_effect=ValueError('sensitive-speed-value')
    assert boot.main(['--profile','driver'])==2
    output=capsys.readouterr();assert not output.out and 'sensitive' not in output.err

def test_invalid_site_fails_without_partial_stdout(readers,capsys):
    readers[1].side_effect=ValueError('private-site-value')
    assert boot.main(['--profile','camera'])==2
    output=capsys.readouterr();assert not output.out and 'private-site' not in output.err

def test_newline_cannot_change_launcher_field_layout(readers):
    readers[1].return_value.camera_serial='id\nextra'
    with pytest.raises(ValueError):boot.values('camera')

def test_address_ready_has_no_fixed_delay():
    pause=Mock();assert address.wait_address('192.168.144.109',30,probe=lambda a:True,sleep=pause)
    pause.assert_not_called()

def test_address_poll_exits_as_soon_as_address_appears():
    now=[0.];calls=[]
    def sleep(n):now[0]+=n;calls.append(n)
    assert address.wait_address('192.168.144.109',30,probe=lambda a:now[0]>=.2,clock=lambda:now[0],sleep=sleep)
    assert now[0]==pytest.approx(.2) and calls==[.1,.1]

def test_missing_address_stays_closed_and_wait_is_bounded():
    now=[0.]
    def sleep(n):now[0]+=n
    assert not address.wait_address('192.168.144.109',.25,probe=lambda a:False,clock=lambda:now[0],sleep=sleep)
    assert now[0]==pytest.approx(.25)

@pytest.mark.parametrize('ip,timeout',[('0.0.0.0',30),('224.0.0.1',30),('not-an-ip',30),('192.168.144.109',0),('192.168.144.109',float('nan'))])
def test_invalid_address_or_timeout_rejected(ip,timeout):
    with pytest.raises(ValueError):address.wait_address(ip,timeout)


def test_planning_still_uses_the_installed_feedback_validator():
    script = (ROOT / 'deploy/boot/run-arm-planning.sh').read_text()
    assert script.strip().endswith(
        'exec "$AGX_WORKSPACE/install/valve_detector/lib/valve_detector/planning_boot"')
    assert 'ros2 launch' not in script
