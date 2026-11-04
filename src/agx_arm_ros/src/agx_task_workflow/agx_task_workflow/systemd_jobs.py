"""Allowlisted user units; no shell commands, PID files, or direct motion processes."""
import logging
import os
from pathlib import Path
import re
import signal
import struct
import subprocess
import time
import uuid

logger = logging.getLogger('valve_detector.systemd_jobs')
safety = logging.getLogger('valve_detector.safety.' + __name__)
POSE_IDS = ('initial', 'recognition', 'rotation', 'handle_horizontal', 'handle_vertical')
RETURN = 'agx-return-initial-pose@'
PREPARE = 'agx-prepare-planning@'


def require_managed_web(environ=None, cgroup=None):
    env = os.environ if environ is None else environ
    membership = Path('/proc/self/cgroup').read_text() if cgroup is None else cgroup
    if (env.get('AGX_SYSTEMD_MANAGED') != '1' or
            not re.fullmatch(r'[0-9a-f]{32}', env.get('INVOCATION_ID', '')) or
            not any(line.split(':', 2)[-1].rstrip('/').endswith('/agx-web.service')
                    for line in membership.splitlines())):
        raise RuntimeError('Web must run in the agx-web user service; manual startup is disabled')


def return_instance(pose, speed, nonce=None):
    from agx_studio_common.speed_limits import requested_speed
    if pose not in POSE_IDS:
        raise ValueError('unsupported return pose')
    speed = requested_speed(speed)
    instance = pose + '-' + struct.pack('!d', speed).hex() + '-' + (nonce or uuid.uuid4().hex)
    decode_return(instance)
    return instance


def decode_return(instance):
    match = re.fullmatch(r'(' + '|'.join(POSE_IDS) + r')-([0-9a-f]{16})-([0-9a-f]{32})', instance)
    if not match:
        raise ValueError('invalid return unit instance')
    from agx_studio_common.speed_limits import requested_speed
    speed = requested_speed(struct.unpack('!d', bytes.fromhex(match[2]))[0])
    return match[1], speed


def checked_unit(unit):
    if unit.startswith(RETURN) and unit.endswith('.service'):
        instance = unit[len(RETURN):-len('.service')]
        if not re.fullmatch(r'(' + '|'.join(POSE_IDS) + r')-[0-9a-f]{16}-[0-9a-f]{32}', instance):
            raise ValueError('invalid return unit instance')
    elif unit.startswith(PREPARE) and unit.endswith('.service'):
        if not re.fullmatch(r'[0-9a-f]{32}', unit[len(PREPARE):-len('.service')]):
            raise ValueError('invalid preparation unit instance')
    else:
        raise ValueError('unit not allowlisted')
    return unit


class MotionUnits:
    def __init__(self, runner=None, audit=None):
        self.runner = subprocess.run if runner is None else runner
        self.audit = audit

    def request(self, action, unit):
        if action not in ('start', 'stop', 'show'):
            raise ValueError('unit action not allowlisted')
        checked_unit(unit)
        if action == 'start' and unit.startswith(RETURN):
            decode_return(unit[len(RETURN):-len('.service')])
        command = ['systemctl', '--user']
        if action != 'show':
            command.append('--no-block')
        command += [action, unit]
        if action == 'show':
            command += ['--property=LoadState,ActiveState,SubState,Result,ExecMainCode,ExecMainStatus,ExecMainStartTimestampMonotonic']
        try:
            result = self.runner(command, capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            safety.error('systemd_jobs: user-manager request failed (details omitted)')
            self._audit(action, unit, False)
            raise RuntimeError('systemd user manager unavailable') from None
        if action != 'show':
            self._audit(action, unit, result.returncode == 0)
        if result.returncode:
            raise RuntimeError('systemd ' + action + ' rejected for ' + unit)
        return result

    def _audit(self, action, unit, ok):
        if self.audit is not None:
            try:
                self.audit({'cmd': action}, {'ok': ok, 'unit': unit})
            except Exception:
                safety.error('systemd_jobs: audit delivery failed (details omitted)')

    def start_return(self, pose, speed):
        return self._start(RETURN + return_instance(pose, speed) + '.service')

    def start_prepare(self):
        return self._start(PREPARE + uuid.uuid4().hex + '.service')

    def _start(self, unit):
        self.request('start', unit)
        return UnitJob(self, unit)


class UnitJob:
    """Process-shaped status adapter; stop always targets this unique allowlisted unit."""
    pid = None

    def __init__(self, owner, unit):
        self.owner, self.unit = owner, checked_unit(unit)
        self._returncode = None
        self._cancelled = False

    @property
    def returncode(self):
        return self.poll()

    def poll(self):
        if self._returncode is not None:
            return self._returncode
        try:
            result = self.owner.request('show', self.unit)
            data = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
            state = data.get('ActiveState')
            if state in ('activating', 'deactivating', 'reloading'):
                return None
            started = int(data.get('ExecMainStartTimestampMonotonic', '0')) > 0
            if state == 'inactive' and not started:
                if not self._cancelled:
                    return None  # A queued start is not a completed success.
                code = -signal.SIGINT
            elif state == 'failed':
                code = int(data.get('ExecMainStatus', '1')) or 1
            elif state in ('active', 'inactive') and started and data.get('SubState') in ('exited', 'dead'):
                code = int(data.get('ExecMainStatus', '1'))
                if data.get('Result') != 'success':
                    code = code or 1
            else:
                return None
        except (RuntimeError, ValueError):
            safety.error('systemd_jobs: unit state unknown; completion not assumed')
            return None
        self._returncode = code
        try:
            self.owner.request('stop', self.unit)  # Release retained completion metadata.
        except RuntimeError:
            logger.warning('systemd_jobs: completed-unit cleanup failed')
        return code

    def send_signal(self, sig):
        if sig not in (signal.SIGINT, signal.SIGTERM):
            raise ValueError('unsupported unit cancellation signal')
        self.owner.request('stop', self.unit)
        self._cancelled = True

    def terminate(self):
        self.send_signal(signal.SIGTERM)

    def wait(self, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.poll()
            if result is not None:
                return result
            time.sleep(.1)
        raise subprocess.TimeoutExpired(['systemctl', '--user', 'show', self.unit], timeout)
