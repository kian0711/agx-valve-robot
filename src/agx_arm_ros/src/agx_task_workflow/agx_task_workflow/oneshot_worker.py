"""Unit-owned motion entry points. Import never starts a process, node, or bus."""
import argparse
from contextlib import contextmanager
import fcntl
import importlib.util
import json
import logging
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading
import _thread
import urllib.request

from agx_studio_common import paths
from agx_task_workflow.systemd_jobs import decode_return, PREPARE, RETURN

logger = logging.getLogger('valve_detector.oneshot_worker')
safety = logging.getLogger('valve_detector.safety.' + __name__)
SERVICES = ['agx-arm-servo.service', 'agx-arm-planning.service', 'agx-arm-driver.service']


def check_chassis():
    from agx_studio_common.web_security import read_web_token
    token = read_web_token()
    request = urllib.request.Request('http://127.0.0.1:8082/api/chassis/state',
                                     headers={'Authorization': 'Bearer ' + token})
    with urllib.request.urlopen(request, timeout=2) as response:
        state = json.load(response)
    if 'data' in state:
        state = state['data']
    connected = state.get('connected')
    status = state.get('state') or state
    if (not connected or (status.get('nav_serial') or {}).get('active') or
            not (status.get('estop') or {}).get('available') or (status.get('estop') or {}).get('active')):
        raise RuntimeError('chassis connection/navigation/estop guard rejected preparation')


class ChassisWatchdog:
    def __init__(self, guard):
        self.guard = guard
        self.closed = threading.Event()
        self.failed = False

    def __enter__(self):
        self.guard()
        def watch():
            while not self.closed.wait(.4):
                try:
                    self.guard()
                except Exception:
                    safety.error('oneshot preparation: chassis watchdog failed; interrupt requested')
                    self.failed = True
                    _thread.interrupt_main()
                    break
        self.thread = threading.Thread(target=watch, daemon=True, name='oneshot-chassis-guard')
        self.thread.start()
        return self

    def __exit__(self, *unused):
        self.closed.set()
        self.thread.join(timeout=3)
        if self.failed and not unused[0]:
            raise RuntimeError('chassis watchdog rejected preparation')
        return False


@contextmanager
def motion_lock(directory=None):
    root = Path(directory) if directory is not None else Path(os.environ.get('XDG_RUNTIME_DIR', '/run/user/' + str(os.getuid())))
    metadata = root.stat()
    if metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) != 0o700:
        raise ValueError('private user runtime directory required')
    fd = os.open(root / 'agx-studio-motion.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        metadata = os.fstat(fd)
        if metadata.st_uid != os.getuid() or not stat.S_ISREG(metadata.st_mode) or stat.S_IMODE(metadata.st_mode) != 0o600:
            raise ValueError('private regular motion lock required')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.set_inheritable(fd, True)  # Keep ownership across the return helper exec.
        yield fd
    finally:
        os.close(fd)


def legacy_startup(path):
    spec = importlib.util.spec_from_file_location('agx_unit_legacy_startup', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, 'run_arm', None)):
        raise ValueError('legacy preparation interface unavailable')
    return module


def prepare_work(instance, *, runner=None, loader=None, guard=None, monitor_factory=None, model_limits=None):
    if not re.fullmatch(r'[0-9a-f]{32}', instance):
        raise ValueError('invalid preparation instance')
    from agx_studio_common.speed_limits import driver_speed
    from agx_studio_common.site_config import load_site
    ceiling = driver_speed()  # Strict policy before any service operation or SDK invocation.
    site = load_site()
    module = (loader or legacy_startup)(paths.autostart_path('startup.py'))
    speed = module.SPEED_PERCENT
    if isinstance(speed, bool) or not isinstance(speed, (float, int)) or not math.isfinite(speed) or speed <= 0:
        raise ValueError('invalid legacy preparation speed')
    module.SPEED_PERCENT = min(speed, ceiling)  # Preserve the current 5%, never raise it.
    module.CAN_INTERFACE = site.arm_can_port
    if model_limits is None:
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        model_limits = JOINT_LIMITS
    run = runner if runner is not None else subprocess.run
    guard = guard or check_chassis
    monitor = monitor_factory or ChassisWatchdog
    guard()
    try:
        run(['systemctl', '--user', 'stop', *SERVICES], capture_output=True, text=True, check=True, timeout=45)
        with monitor(guard):
            module.run_arm(check_only=False, seed_limits=model_limits, prepare_planning=True)
    finally:
        # Match the old restoration behavior, including partial stop failures.
        run(['systemctl', '--user', 'start', *SERVICES], capture_output=True, text=True, check=True, timeout=45)


def return_work(instance, *, execv=None):
    pose, speed = decode_return(instance)
    script = paths.workspace_path('src/hrsnav/return_initial_pose.py')
    if not script.is_file():
        raise ValueError('installed return helper source missing')
    command = [sys.executable, str(script), '--execute', '--speed-deg-s', repr(speed), '--pose-id', pose]
    (execv or os.execv)(sys.executable, command)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['prepare', 'return'])
    parser.add_argument('instance')
    args = parser.parse_args(argv)
    try:
        prefix = PREPARE if args.operation == 'prepare' else RETURN
        unit = prefix + args.instance + '.service'
        from agx_task_workflow.systemd_jobs import checked_unit
        checked_unit(unit)
        cgroup = Path('/proc/self/cgroup').read_text()
        if (not re.fullmatch(r'[0-9a-f]{32}', os.environ.get('INVOCATION_ID', '')) or
                not any(line.split(':', 2)[-1].endswith('/' + unit) for line in cgroup.splitlines())):
            raise RuntimeError('motion worker must run inside its own user oneshot unit')
        from agx_studio_common.mode import load_mode
        from agx_studio_common.logging_bridge import configure_module_logging
        logging.basicConfig(level=logging.INFO)
        configure_module_logging(load_mode())
        with motion_lock():
            if args.operation == 'prepare':
                prepare_work(args.instance)
            else:
                return_work(args.instance)
        return 0
    except KeyboardInterrupt:
        safety.error('oneshot worker interrupted; verify physical stop')
        return 130
    except Exception:
        safety.error('oneshot worker failed; see unit status and physical estop (details omitted)')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
