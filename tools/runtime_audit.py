#!/usr/bin/env python3
"""Read-only runtime audit; fingerprint capture requires the project write lease."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

ROOT = Path('/home/dog/agx_arm')
PACKAGES = ('agx_arm_ctrl', 'agx_arm_bridge', 'agx_studio_common',
            'agx_studio_web', 'agx_task_workflow', 'valve_perception',
            'agx_chassis_bridge', 'hm_motor_control')
UNITS = ('agx-arm-driver.service', 'agx-arm-servo.service', 'agx-web.service',
         'agx-valve-detector.service', 'agx-camera.service', 'g11-gripper-knob.service',
         'g11-osd.service')
EXTERNAL = ('/home/dog/map3d_20261103/server.py',
            '/home/dog/map3d_20261103/viewer.html',
            '/home/dog/map3d_20261103/fire_live_mqtt.py',
            '/home/dog/map3d_20261103/embed.js', '/home/dog/arm-video-rtc/server.py',
            '/home/dog/g11-hm-control/gripper_knob.py',
            '/home/dog/g11-hm-control/arm_joystick.py',
            '/home/dog/g11-hm-control/chassis_joystick.py')
BASELINE = ROOT / 'runtime-private/release/current.json'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(args):
    return subprocess.check_output(args, cwd=ROOT, text=True, timeout=10).strip()


def installed_package(root, package):
    site = root / 'install' / package / 'lib/python3.10/site-packages'
    direct = site / package
    if direct.is_dir():
        if not direct.resolve().is_relative_to(root.resolve()):
            raise ValueError('Runtime package outside canonical workspace: ' + package)
        return direct
    candidates = []
    for link in site.glob('*.egg-link'):
        target = Path(link.read_text().splitlines()[0])
        if not target.is_absolute():
            target = site / target
        candidate = target / package
        if candidate.is_dir():
            if not candidate.resolve().is_relative_to(root.resolve()):
                raise ValueError('Runtime package outside canonical workspace: ' + package)
            candidates.append(candidate)
    if len(candidates) != 1:
        raise ValueError('Runtime package missing or ambiguous: ' + package)
    return candidates[0]


def inventory(root=ROOT):
    records, issues = {}, []
    for package in PACKAGES:
        source = root / 'src/agx_arm_ros/src' / package
        if not (source / package).is_dir():
            issues.append('source package missing: ' + package)
        try:
            destination = installed_package(root, package)
        except ValueError as exc:
            issues.append(str(exc))
            destination = root / 'install' / package / 'MISSING'
        pairs = ((source / package, destination),
                 (source / 'static', root / 'install' / package / 'share' / package / 'static'))
        for folder, target in pairs:
            for path in sorted(folder.rglob('*')):
                if path.suffix not in ('.py', '.js', '.html', '.css') or '__pycache__' in path.parts:
                    continue
                relative = str(path.relative_to(root))
                installed = target / path.relative_to(folder)
                actual = digest(installed) if installed.is_file() else None
                records[relative] = {'source': digest(path), 'installed': actual}
                if records[relative]['source'] != actual:
                    issues.append('source/install mismatch: ' + relative)
    for folder in ('deploy/boot', 'deploy/hardware', 'tools'):
        for path in sorted((root / folder).glob('*')):
            if path.is_file() and path.suffix in ('.py', '.sh'):
                records[str(path.relative_to(root))] = {'source': digest(path)}
    for name in EXTERNAL:
        path = Path(name)
        records[name] = {'source': digest(path) if path.is_file() else None}
        if not path.is_file():
            issues.append('registered external file missing: ' + name)
    return records, issues


def changes(before, after):
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))


def service_states():
    raw = run(['systemctl', '--user', 'show', *UNITS, '-p', 'Id', '-p',
               'ActiveState', '-p', 'NRestarts', '-p', 'MainPID', '-p', 'ControlGroup'])
    result = {}
    for block in raw.split('\n\n'):
        fields = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
        if fields.get('Id'):
            result[fields.pop('Id')] = fields
    return result


def arm_status():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:8082/api/arm/status', timeout=5) as response:
        return json.load(response)


def resources():
    mem = {line.split(':')[0]: int(line.split()[1])
           for line in Path('/proc/meminfo').read_text().splitlines()}
    return {'cpus': os.cpu_count(), 'load': list(os.getloadavg()),
            'available_mb': round(mem['MemAvailable'] / 1024),
            'total_mb': round(mem['MemTotal'] / 1024),
            'swap_used_mb': round((mem['SwapTotal'] - mem['SwapFree']) / 1024)}


def report():
    records, issues = inventory()
    git_status = run(['git', 'status', '--porcelain=v1', '-uall'])
    dirty_count = len(git_status.splitlines()) if git_status else 0
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    drift = changes(baseline.get('files', {}), records) if baseline else None
    services = service_states()
    for name in UNITS[:3]:
        if services.get(name, {}).get('ActiveState') != 'active':
            issues.append('required service not active: ' + name)
    try:
        status = arm_status()
        telemetry = status.get('telemetry', {})
        arm = {'fresh': telemetry.get('fresh'), 'fault': telemetry.get('error'),
               'arm_status': telemetry.get('arm_status'), 'boot_ready': status.get('boot_home', {}).get('ready'),
               'jog_ready': status.get('jog_ready'), 'session': status.get('jog_session'),
               'gripper': telemetry.get('gripper'), 'stop': status.get('last_jog_stop'),
               'driver': status.get('driver_report')}
        if arm['fresh'] is not True or arm['fault'] != 0 or arm['arm_status'] != 0:
            issues.append('arm feedback stale or faulted')
    except (OSError, ValueError) as exc:
        arm = {'unavailable': type(exc).__name__}
        issues.append('arm status unavailable')
    host, warnings = resources(), []
    if dirty_count:
        warnings.append('working tree has ' + str(dirty_count) + ' pre-existing or pending changes')
    if host['load'][0] > host['cpus']:
        warnings.append('load exceeds CPU count; measure interval CPU before attributing cause')
    if host['available_mb'] < 512:
        warnings.append('available memory below 512 MB')
    if drift is None:
        warnings.append('no runtime fingerprint captured')
    elif drift:
        warnings.append('runtime differs from recorded fingerprint')
    return {'timestamp': time.time(), 'git': {'branch': run(['git', 'branch', '--show-current']),
            'commit': run(['git', 'rev-parse', 'HEAD']), 'dirty_count': dirty_count},
            'issues': issues, 'file_count': len(records),
            'fingerprint': baseline.get('fingerprint'), 'changed_since_capture': drift,
            'services': services, 'resources': host, 'arm': arm, 'warnings': warnings,
            'scope': 'on-disk code hashes; not proof of code loaded into running processes'}


def process_ticks(pid):
    fields = Path('/proc/' + str(pid) + '/stat').read_text().rsplit(')', 1)[1].split()
    return int(fields[19]), int(fields[11]) + int(fields[12])


def unit_pids(state):
    group = state.get('ControlGroup', '').lstrip('/')
    if group:
        for base in ('/sys/fs/cgroup', '/sys/fs/cgroup/systemd'):
            directory = Path(base) / group
            if directory.is_dir():
                result = set()
                for path in directory.rglob('cgroup.procs'):
                    result.update(int(v) for v in path.read_text().split())
                if result:
                    return result
    return {int(state['MainPID'])} if int(state.get('MainPID', '0')) else set()


def profile(seconds):
    before = {}
    for name, state in service_states().items():
        ticks = {}
        for pid in unit_pids(state):
            try:
                ticks[pid] = process_ticks(pid)
            except (OSError, ValueError):
                pass
        before[name] = ticks
    started = time.monotonic()
    time.sleep(seconds)
    elapsed = time.monotonic() - started
    cpu, missing = {}, {}
    for name, processes in before.items():
        total, lost = 0, 0
        for pid, (start, ticks) in processes.items():
            try:
                now_start, now_ticks = process_ticks(pid)
                if start != now_start:
                    lost += 1
                else:
                    total += now_ticks - ticks
            except (OSError, ValueError):
                lost += 1
        cpu[name] = round(total / os.sysconf('SC_CLK_TCK') / elapsed * 100, 1)
        if lost:
            missing[name] = lost
    return {'interval_s': elapsed, 'service_cpu_percent_one_core': cpu,
            'exited_processes': missing, 'resources': resources()}


def capture(label):
    from project_entry import assert_lease
    assert_lease()
    records, issues = inventory()
    if issues:
        raise ValueError('Resolve source/install drift before capture: ' + '; '.join(issues))
    payload = {'label': label, 'captured_at': time.time(),
               'git_commit': run(['git', 'rev-parse', 'HEAD']),
               'working_tree_dirty': bool(run(['git', 'status', '--porcelain'])),
               'files': records, 'services': service_states(),
               'fingerprint': hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest(),
               'scope': 'fingerprint only; rollback needs reviewed Git changes and private configuration backup'}
    BASELINE.parent.mkdir(parents=True, exist_ok=True)
    temp = BASELINE.with_suffix('.new')
    temp.write_text(json.dumps(payload, indent=2) + '\n')
    temp.chmod(0o600)
    if BASELINE.exists():
        previous = BASELINE.with_name('previous.json')
        previous.write_bytes(BASELINE.read_bytes())
        previous.chmod(0o600)
    temp.replace(BASELINE)
    return {'fingerprint': payload['fingerprint'], 'files': len(records),
            'working_tree_dirty': payload['working_tree_dirty']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    sub.add_parser('check')
    prof = sub.add_parser('profile'); prof.add_argument('--seconds', type=int, default=20)
    cap = sub.add_parser('capture'); cap.add_argument('--label', required=True)
    args = p.parse_args()
    if args.action == 'profile':
        if not 1 <= args.seconds <= 60:
            p.error('profile interval must be 1..60 seconds')
        result = profile(args.seconds)
    elif args.action == 'capture':
        result = capture(args.label)
    else:
        result = report()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get('issues') else 0


if __name__ == '__main__':
    raise SystemExit(main())
