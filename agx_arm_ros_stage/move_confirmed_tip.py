"""One supervised move through the Web API; no protection settings are changed."""
import json
import math
import threading
import time
import urllib.request
import uuid

BASE = 'http://127.0.0.1:8082'
CLIENT = 'confirmed-tip-' + uuid.uuid4().hex


def status():
    with urllib.request.urlopen(BASE + '/api/arm/status', timeout=3) as response:
        return json.load(response)


def post(command):
    data = dict(command, client=CLIENT)
    request = urllib.request.Request(BASE + '/api/arm', data=json.dumps(data).encode(),
                                     headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=3) as response:
        result = json.load(response)
    if not result.get('ok'):
        raise RuntimeError(result)


def idle(s):
    t = s['telemetry']
    assert t['fresh'] and not t['error'], 'feedback stale or fault'
    assert not t['busy'] and not t['holding'] and not t['controller_active'], 'arm not idle'
    assert not s['teach_active'] and not s['teach_pending'], 'teaching active'
    assert s['control_mode_fresh'] and s['control_mode'] == 1, 'not mode 1'


def segment(delta, preview):
    seq = time.time_ns() // 1000000
    finished = threading.Event()
    failures = []
    owned = False

    def heartbeat():
        while not finished.wait(.2):
            try:
                post({'cmd': 'xyz_heartbeat', 'seq': seq})
            except Exception as exc:
                failures.append(str(exc))
                return

    thread = threading.Thread(target=heartbeat, daemon=True)
    try:
        thread.start()
        post({'cmd': 'xyz_preview' if preview else 'xyz_move', 'seq': seq,
              'increments_mm': delta, 'speed_mm_s': 5})
        owned = True
        deadline = time.monotonic() + 35
        idle_since = None
        while time.monotonic() < deadline:
            if failures:
                raise RuntimeError('heartbeat failure: ' + failures[0])
            s = status()
            assert s['telemetry']['fresh'] and not s['telemetry']['error'], 'feedback stale or fault'
            op = s.get('xyz_operation', {})
            if op.get('seq') == seq:
                if op['phase'] in ('failed', 'stopped'):
                    raise RuntimeError(op)
                if op['phase'] == ('preview' if preview else 'done'):
                    # Action-status messages can briefly lag the verified result.
                    # Wait for a quiet controller before starting another segment.
                    if s['telemetry']['controller_active'] or s['telemetry']['busy']:
                        idle_since = None
                        time.sleep(.2)
                        continue
                    if idle_since is None:
                        idle_since = time.monotonic()
                    if time.monotonic() - idle_since < .6:
                        time.sleep(.2)
                        continue
                    print(json.dumps({'segment_seq': seq, 'preview': preview, 'operation': op,
                                      'actual_tcp_mm': [round(v*1000,3) for v in s['telemetry']['p']]}), flush=True)
                    owned = False
                    return s
            time.sleep(.2)
        raise RuntimeError('segment completion timeout')
    finally:
        finished.set()
        thread.join(timeout=4)
        if owned:
            post({'cmd': 'stop'})


def main():
    s = status()
    idle(s)
    extension = [s['transforms']['gripper_base'][i][2] for i in range(3)]
    target = [[-.3253, -.0476, .1358][i] - .07*extension[i] for i in range(3)]
    orientation = s['telemetry']['q']
    print('TCP_TARGET_MM', [round(v*1000,3) for v in target], flush=True)
    if not s['execution_ready']:
        post({'cmd': 'enable'})
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            s = status()
            idle(s)
            if s['execution_ready']:
                break
            time.sleep(.2)
        assert s['execution_ready'], 'execution not ready; no motion sent'
    for number in range(10):
        s = status()
        idle(s)
        q = s['telemetry']['q']
        dot = abs(sum(a*b for a,b in zip(q,orientation)))
        assert 2*math.acos(min(1,dot)) < math.radians(2), 'orientation drift'
        distance = math.dist(s['telemetry']['p'], target)
        if distance < .001:
            direction = [s['transforms']['gripper_base'][i][2] for i in range(3)]
            tip = [s['telemetry']['p'][i] + .07*direction[i] for i in range(3)]
            assert math.dist(tip,[-.3253,-.0476,.1358]) < .002, 'tip verification failed'
            print('VERIFIED_TIP_MM', [round(v*1000,3) for v in tip], flush=True)
            return
        delta = [(target[i]-s['telemetry']['p'][i])*1000*min(1,.04/distance) for i in range(3)]
        print('SEGMENT', number+1, 'DELTA_MM', delta, flush=True)
        segment(delta, True)
        segment(delta, False)
    raise RuntimeError('segment count limit')


if __name__ == '__main__':
    main()
