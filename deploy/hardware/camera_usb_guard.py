#!/usr/bin/env python3
"""Supervise only the camera. Never reset USB or send robot commands."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path('/home/dog/agx_arm')
CONFIG = ROOT / 'runtime-private/config'
USB = Path('/sys/bus/usb/devices')
NET = Path('/sys/class/net')
BOOT = Path('/proc/sys/kernel/random/boot_id')
MANIFEST = CONFIG / 'usb-camera-topology.json'
HEALTH = CONFIG / 'usb-camera-health.json'
FAULT = CONFIG / 'usb-camera-fault.json'
IDS = {'can': ('1d50', '606f'), 'color': ('2bc5', '0557'),
       'depth': ('2bc5', '0657')}
STOP = False


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name+'.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def topology(usb=USB):
    found = {key: [] for key in IDS}
    for device in usb.iterdir():
        try:
            identity = ((device/'idVendor').read_text().strip(),
                        (device/'idProduct').read_text().strip())
        except (FileNotFoundError, NotADirectoryError):
            continue
        for key, expected in IDS.items():
            if identity == expected:
                found[key].append(device.name)
    if any(len(paths) != 1 for paths in found.values()):
        raise ValueError('相机或 CAN 设备缺失/重复，请检查 USB 接线和供电')
    return {key: paths[0] for key, paths in found.items()}


def inspect(expected, usb=USB, net=NET):
    current = topology(usb)
    if current != expected:
        raise ValueError('USB 接线与已验证位置不同，请恢复已验证接口后人工核验')
    channel = net/'can0'
    if (channel/'device').resolve().parent.name != current['can']:
        raise ValueError('can0 对应的硬件身份不符')
    if not int((channel/'flags').read_text().strip(), 16) & 1:
        raise ValueError('CAN 接口未启动，相机暂不加载')
    return int((channel/'statistics/rx_packets').read_text().strip())


def arm_ready():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:8082/api/arm/status', timeout=1) as response:
        status = json.load(response)
    telemetry = status.get('telemetry') or {}
    return (telemetry.get('fresh') is True and telemetry.get('error') == 0
            and status.get('boot_home', {}).get('ready') is True
            and not telemetry.get('controller_active')
            and not telemetry.get('holding'))


def publish(state, reason):
    atomic_json(HEALTH, {'state': state, 'reason': reason,
                        'boot_id': BOOT.read_text().strip(),
                        'monotonic': time.monotonic(), 'time': time.time()})


def latch(reason):
    atomic_json(FAULT, {'reason': reason, 'boot_id': BOOT.read_text().strip(),
                       'time': time.time()})
    publish('blocked', reason)
    print(reason, file=sys.stderr, flush=True)
    return 78


class RxWatch:
    def __init__(self, count, now):
        self.count, self.changed = count, now

    def check(self, count, now):
        if count < self.count:
            raise ValueError('CAN 接口被重新创建，请人工恢复')
        if count != self.count:
            self.count, self.changed = count, now
        if now-self.changed >= 3:
            raise ValueError('CAN 连续 3 秒无接收反馈，相机已暂停，请人工检查')


def stop_child(child):
    # The ROS launcher can exit while its camera children remain alive.
    # Kill only this child's private process group, even if its leader exited.
    try:
        os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        child.wait(timeout=4)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(child.pid, 0)
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    try:
        child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        print('Camera process is still waiting in the kernel; manual inspection required',
              file=sys.stderr, flush=True)


def stopped(signum, frame):
    global STOP
    STOP = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--clear', action='store_true')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    try:
        expected = json.loads(MANIFEST.read_text())
        if not isinstance(expected, dict) or set(expected) != set(IDS) or any(not isinstance(v, str) for v in expected.values()):
            raise ValueError('USB 接线基线无效')
    except (OSError, ValueError, TypeError):
        if args.check or args.clear:
            print('USB 接线基线缺失或无效', file=sys.stderr)
            return 78
        return latch('USB 接线基线缺失或无效，请通过统一入口核验')
    if args.check:
        try:
            count = inspect(expected)
            print(json.dumps({'ok': True, 'rx_packets': count,
                              'latched': FAULT.exists()}))
            return 78 if FAULT.exists() else 0
        except (OSError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 78
    if args.clear:
        sys.path.insert(0, str(ROOT/'tools'))
        from project_entry import assert_lease
        assert_lease()
        inspect(expected)
        if not arm_ready():
            raise ValueError('机械臂反馈/回位或静止条件未满足，保留故障锁定')
        FAULT.unlink(missing_ok=True)
        publish('stopped', '故障已人工核验清除，可重新启动相机')
        return 0
    if not command:
        parser.error('camera command required')
    signal.signal(signal.SIGTERM, stopped)
    signal.signal(signal.SIGINT, stopped)
    if FAULT.exists():
        publish('blocked', '上次 USB/CAN 故障尚未人工核验，相机保持暂停')
        return 78
    # The shared USB hub, not the arm's pose or the HTTP server, is the
    # hardware dependency. Keep the stricter manual --clear check above.
    previous = None
    while not STOP:
        try:
            count = inspect(expected)
            if previous is not None and count > previous:
                break
            previous = count
            reason = '等待共享 USB 总线 CAN 接收计数更新'
        except (OSError, ValueError) as exc:
            previous = None
            reason = str(exc)
        publish('waiting', reason)
        time.sleep(1)
    if STOP:
        publish('stopped', '相机已停止')
        return 0
    # Check once more immediately before launch. No automatic topology adoption.
    try:
        latest = inspect(expected)
        if latest < count or FAULT.exists():
            raise ValueError('相机启动前 CAN 重建或 USB 故障锁定')
        count = latest
    except (OSError, ValueError) as exc:
        return latch(str(exc))
    child = subprocess.Popen(command, start_new_session=True)
    watcher = RxWatch(count, time.monotonic())
    last_publish = 0.
    try:
        while not STOP:
            try:
                watcher.check(inspect(expected), time.monotonic())
            except (OSError, ValueError) as exc:
                return latch(str(exc))
            if child.poll() is not None:
                return latch('相机进程已退出，已停止自动重试，请检查相机与 USB 链路')
            if time.monotonic()-last_publish >= 5:
                publish('healthy', 'USB 接线及 CAN 接收正常')
                last_publish = time.monotonic()
            time.sleep(.5)
        publish('stopped', '相机已停止')
        return 0
    finally:
        stop_child(child)


if __name__ == '__main__':
    raise SystemExit(main())
