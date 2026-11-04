"""Exercise audit decisions as data, never by attempting dangerous operations."""
import os
from pathlib import Path
import socket
import pytest
import agx_test_guard as guard


@pytest.mark.parametrize('event,args', [
    ('socket.__new__', (None, getattr(socket, 'AF_CAN', 29), 3, 1)),
    ('subprocess.Popen', ('systemctl', ['systemctl', '--user', 'restart', 'agx-arm-driver'], None, {})),
    ('os.system', (b'cansend can0 001#00',)),
    ('socket.connect', (None, ('192.168.10.45', 8082))),
    ('socket.connect', (None, ('127.0.0.1', 8083))),
    ('socket.bind', (None, ('127.0.0.1', 8094))),
    ('open', (str(guard._REAL_HOME / '.config/agx-studio/mode.yaml'), 'r', 0)),
    ('open', (str(guard._REAL_HOME / 'agx_arm_ws/install/example'), 'w', 0)),
])
def test_forbidden_operation_is_rejected_without_execution(event, args):
    rejected = []
    guard.enforce(event, args, lambda *entry: rejected.append(entry))
    assert rejected and rejected[0][0] == event


@pytest.mark.parametrize('event,args', [
    ('socket.connect', (None, ('127.0.0.1', 54321))),
    ('socket.bind', (None, ('127.0.0.1', 0))),
    ('open', ('/tmp/agx-fixture/mode.yaml', 'w', 0)),
])
def test_ephemeral_loopback_and_temporary_files_allowed(event, args):
    rejected = []
    guard.enforce(event, args, lambda *entry: rejected.append(entry))
    assert not rejected


def test_every_case_has_explicit_startup_mode_and_temporary_home(agx_startup_mode):
    assert os.environ['AGX_MODE'] == agx_startup_mode
    assert Path.home().is_relative_to('/tmp')
    assert Path(os.environ['XDG_CONFIG_HOME']).is_relative_to('/tmp')
