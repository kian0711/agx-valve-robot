"""Install an exact reviewed arm-module manifest; never command robot motion."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET


WEB_UNIT = 'agx-web.service'
PROTECTED_UNITS = (
    'agx-arm-driver.service', 'agx-arm-planning.service', 'agx-arm-servo.service',
    'hm-motor.service', 'g11-hm-knob.service', 'g11-chassis-joystick.service',
    'g11-posture-switch.service', 'g11-osd.service', 'g11-gimbal-video.service',
    'g11-camera-rtsp.service', 'g11-*.service',
)
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# These packages are installed as copies on this robot. Updating source alone
# cannot expose new modules to the service's existing Python environment.
RUNTIME_MODULES = {
    'agx_arm_bridge': ('arm_application', 'arm_commands', 'arm_state', 'arm_model',
                       'planning_lifecycle', 'snapshot_diagnostics', 'arm_bridge'),
    'agx_studio_common': ('snapshot_acceptance',),
}


def runtime_entries(entries):
    result = []
    for entry in entries:
        for package, names in RUNTIME_MODULES.items():
            prefix = 'src/agx_arm_ros/src/' + package + '/' + package + '/'
            if entry['path'].startswith(prefix) and entry['path'][len(prefix):] in [n + '.py' for n in names]:
                result.append(dict(entry, source_path=entry['path'], path=(
                    'install/' + package + '/lib/python3.10/site-packages/' + package + '/' +
                    entry['path'][len(prefix):])))
    return result


def web_environment():
    pid = subprocess.check_output(
        ['systemctl', '--user', 'show', WEB_UNIT, '-p', 'MainPID', '--value'], text=True).strip()
    if not pid.isdecimal() or int(pid) <= 0:
        raise RuntimeError('The existing Web service must be running before deployment')
    return dict(item.split('=', 1) for item in
                Path('/proc/' + pid + '/environ').read_text().split('\0') if '=' in item)


def verify_runtime_imports(root, environment):
    code = '''import sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root / 'test_support'))
import agx_test_guard
agx_test_guard.install('/tmp/arm-deploy-import-isolation.jsonl')
from agx_arm_bridge.arm_application import ArmApplication
from agx_studio_web.web_arm import WebArm
from valve_detector.web_arm import WebArm as LegacyArm
from agx_arm_bridge import arm_bridge, arm_state
from agx_studio_common import snapshot_acceptance
assert WebArm is LegacyArm is ArmApplication
assert hasattr(arm_bridge.Bridge, 'emit')
for module in (arm_bridge, arm_state, snapshot_acceptance):
    assert Path(module.__file__).resolve().is_relative_to(root), module.__name__
print('runtime arm imports verified without creating a robot node')
'''
    subprocess.run([sys.executable, '-c', code, str(root)], check=True, timeout=30,
                   env=dict(environment, PYTHONDONTWRITEBYTECODE='1'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_idle(values):
    """Reject unknown or active state before updating the Web process."""
    arm = values['arm']
    t = arm.get('telemetry') or {}
    if t.get('fresh') is not True or t.get('error') != 0:
        raise RuntimeError('Fresh fault-free arm feedback is required')
    if arm.get('control_mode_fresh') is not True or arm.get('control_mode') != 1:
        raise RuntimeError('Normal control-mode feedback is required')
    flags = (t.get('busy'), t.get('holding'), t.get('controller_active'), t.get('stop_pending'),
             arm.get('servo_driver_active'), arm.get('teach_active'), arm.get('teach_pending'),
             (arm.get('saved_pose') or {}).get('active'))
    if any(flags):
        raise RuntimeError('Arm control is active; leave the running session alone')
    if not (arm.get('boot_home') or {}).get('ready'):
        raise RuntimeError('Boot homing is incomplete; do not restart its coordinator')
    if (arm.get('xyz_operation') or {}).get('phase') in ('planning', 'executing', 'starting'):
        raise RuntimeError('An XYZ operation is active')
    if values['direction'].get('active') is not False:
        raise RuntimeError('Chassis direction state is active or unknown')
    if values['workflow'].get('active') or values['workflow'].get('prepared'):
        raise RuntimeError('A valve workflow is active or prepared')
    if values['queue'].get('state') not in ('idle', 'done', 'failed', 'cancelled'):
        raise RuntimeError('Task queue is active or unknown')
    if not isinstance(values['jobs'], list) or any(
            job.get('phase') not in ('ready', 'done', 'failed', 'cancelled')
            for job in values['jobs']):
        raise RuntimeError('A task is active or its state is unknown')
    motor = values['motor']
    if motor.get('active') or motor.get('enable_requested'):
        raise RuntimeError('Leave the active motor-control session alone')


def read_json(path):
    with OPENER.open('http://127.0.0.1:8082' + path, timeout=5) as response:
        data = json.load(response)
    if isinstance(data, dict) and data.get('ok') is False:
        raise RuntimeError('Status read rejected: ' + path)
    return data.get('data', data) if isinstance(data, dict) else data


def idle_snapshot(config_dir):
    # Read arm last, after potentially slower SDK-backed status requests.
    routes = {'direction': '/api/chassis/direction', 'workflow': '/api/valve/workflow',
              'queue': '/api/dog-ops/queue', 'jobs': '/api/dog-ops/jobs',
              'motor': '/api/hm-motor/status', 'arm': '/api/arm/status'}
    values = {key: read_json(route) for key, route in routes.items()}
    check_idle(values)
    check_gimbal_boot(config_dir / 'gimbal-home.json',
                      Path('/proc/sys/kernel/random/boot_id').read_text().strip())
    return values


def check_gimbal_boot(config, boot_id):
    """A Web reload must not trigger an unattempted automatic gimbal move."""
    if not config.exists():
        return
    saved = json.loads(config.read_text())
    if saved.get('enabled') and saved.get('last_boot_id') != boot_id:
        raise RuntimeError('Gimbal startup action is pending; leave its coordinator running')


def protected_pids():
    result = subprocess.run(
        ['systemctl', '--user', 'show', *PROTECTED_UNITS, '-p', 'Id', '-p', 'MainPID'],
        capture_output=True, text=True, check=True, timeout=10)
    out = {}
    for block in result.stdout.strip().split('\n\n'):
        values = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
        if values.get('Id'):
            out[values['Id']] = values.get('MainPID')
    return out


def validate_reports(directory):
    results = {}
    required = {'controls-production': 205, 'controls-debug': 205,
                'motor-production': 99, 'driver-production': 156, 'installer-production': 24}
    for name, minimum in required.items():
        root = ET.parse(directory / (name + '.xml')).getroot()
        cases = list(root.iter('testcase'))
        failed = [case for case in cases if case.find('failure') is not None or case.find('error') is not None]
        passed = [case for case in cases if case.find('failure') is None
                  and case.find('error') is None and case.find('skipped') is None]
        if len(passed) < minimum or failed:
            raise RuntimeError('Required functional validation did not pass: ' + name)
        results[name] = len(passed)
    return results


def atomic_write(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class FileTransaction:
    def __init__(self, root, candidate, manifest, backup):
        self.root, self.candidate, self.backup = root.resolve(), candidate.resolve(), backup
        self.entries = list(manifest['files']) + runtime_entries(manifest['files'])
        self.applied = []
        seen = set()
        for entry in self.entries:
            name = entry['path']
            rel = Path(name)
            if rel.is_absolute() or '..' in rel.parts or name in seen:
                raise ValueError('Invalid or duplicate manifest path')
            seen.add(name)
            is_runtime = 'source_path' in entry
            expected = runtime_entries([dict(entry, path=entry.get('source_path', ''))])
            allowed_runtime = is_runtime and len(expected) == 1 and expected[0]['path'] == name
            allowed = (allowed_runtime or (not is_runtime and (
                       (name.startswith('src/agx_arm_ros/src/') and rel.suffix == '.py')
                       or name in ('deploy/arm_control_modules.py', 'WORKSPACE_MAP.md')
                       or name == 'docs/ARM_CONTROL_MODULES_20261113.md')))
            if not allowed:
                raise ValueError('Manifest path is outside the arm refactor scope: ' + name)
            source = self.candidate / entry.get('source_path', name)
            target = self.root / rel
            if not source.resolve().is_relative_to(self.candidate) or not target.parent.resolve().is_relative_to(self.root):
                raise ValueError('Manifest path crosses a symlink boundary')
            if sha(source.read_bytes()) != entry['sha256']:
                raise RuntimeError('Candidate bytes do not match manifest: ' + name)
            actual = sha(target.read_bytes()) if target.exists() else None
            if actual != entry['before_sha256']:
                raise RuntimeError('Live file changed since the reviewed baseline: ' + name)

    def apply(self):
        self.backup.mkdir(parents=True, mode=0o700)
        for entry in self.entries:
            target = self.root / entry['path']
            actual = sha(target.read_bytes()) if target.exists() else None
            if actual != entry['before_sha256']:
                raise RuntimeError('Live file changed immediately before installation: ' + entry['path'])
            mode = target.stat().st_mode & 0o777 if target.exists() else 0o644
            if target.exists():
                old = self.backup / entry['path']
                atomic_write(old, target.read_bytes(), mode)
            atomic_write(target, (self.candidate / entry.get('source_path', entry['path'])).read_bytes(), mode)
            self.applied.append(entry)

    def rollback(self):
        for entry in reversed(self.applied):
            target = self.root / entry['path']
            if not target.exists() or sha(target.read_bytes()) != entry['sha256']:
                raise RuntimeError('Preserve concurrent edits during rollback: ' + entry['path'])
            old = self.backup / entry['path']
            if entry['before_sha256'] is None:
                target.unlink()  # Only a newly created, unchanged file owned by this transaction.
            else:
                atomic_write(target, old.read_bytes(), old.stat().st_mode & 0o777)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--reports', type=Path, required=True)
    parser.add_argument('--backup', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--reload-web', action='store_true')
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    reports = validate_reports(args.reports)
    transaction = FileTransaction(args.root, args.candidate, manifest, args.backup / 'files')
    environment = web_environment()
    config_dir = Path(environment.get('AGX_STUDIO_CONFIG_DIR', str(Path.home() / '.config/agx-studio')))
    before = protected_pids()
    idle_snapshot(config_dir)
    time.sleep(.5)
    idle_snapshot(config_dir)
    if not args.apply:
        print(json.dumps({'phase': 'reviewed', 'files': len(transaction.entries), 'checks': reports,
                          'protected_service_pids': before}, ensure_ascii=False))
        return
    restarted = False
    try:
        transaction.apply()
        verify_runtime_imports(args.root, environment)
        if args.reload_web:
            idle_snapshot(config_dir)
            restarted = True
            subprocess.run(['systemctl', '--user', 'restart', WEB_UNIT], check=True, timeout=30)
            deadline = time.monotonic() + 35
            while True:
                try:
                    arm = read_json('/api/arm/status')
                    telemetry = arm.get('telemetry') or {}
                    if telemetry.get('fresh') and telemetry.get('error') == 0 and arm.get('jog_ready'):
                        break
                except Exception:
                    pass  # Startup polling only; no control action is retried.
                if time.monotonic() >= deadline:
                    raise RuntimeError('Updated Web did not obtain healthy arm feedback')
                time.sleep(.3)
        after = protected_pids()
        if before != after:
            raise RuntimeError('A protected service changed during installation')
        result = {'phase': 'active' if restarted else 'installed',
                  'time': datetime.now().isoformat(), 'files': len(transaction.entries),
                  'checks': reports, 'revision': manifest.get('revision'),
                  'protected_service_pids_before': before, 'protected_service_pids_after': after,
                  'restarted_services': [WEB_UNIT] if restarted else []}
        args.backup.mkdir(parents=True, exist_ok=True)
        (args.backup / 'deployment-result.json').write_text(json.dumps(result, indent=2))
        print(json.dumps(result, ensure_ascii=False))
    except BaseException:
        transaction.rollback()
        if restarted:
            subprocess.run(['systemctl', '--user', 'restart', WEB_UNIT], check=True, timeout=30)
        raise


if __name__ == '__main__':
    main()
