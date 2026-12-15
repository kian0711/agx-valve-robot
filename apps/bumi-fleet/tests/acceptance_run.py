"""Repeatable HTTP acceptance run against an isolated, disposable database."""
import argparse
from collections import Counter
import hashlib
import http.client
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import create_server
from product import PRODUCT_VERSION


class Client:
    counts = Counter()
    count_lock = threading.Lock()

    def __init__(self, port):
        self.port, self.cookie, self.token = port, '', ''

    def call(self, method, path, data=None, expected=200, request_id=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        headers = {'Content-Type': 'application/json', 'Cookie': self.cookie,
                   'X-Fleet-Token': self.token, 'X-Request-ID': request_id or secrets.token_hex(16)}
        try:
            conn.request(method, path, None if data is None else json.dumps(data).encode(), headers)
            response = conn.getresponse()
            cookie = response.getheader('Set-Cookie')
            body = response.read()
            with self.count_lock:
                self.counts[f'{method} {path.split("?")[0]} {response.status}'] += 1
            if response.status != expected:
                raise AssertionError(f'{method} {path.split("?")[0]}: expected {expected}, got {response.status}')
            if cookie:
                self.cookie = cookie.split(';')[0]
            return json.loads(body)
        finally:
            conn.close()

    def login(self, name, password):
        self.call('POST', '/api/login', {'name': name, 'password': password})
        self.token = self.call('GET', '/api/session')['token']
        return self


def run(seconds, report_path):
    started = time.monotonic()
    report = {'version': PRODUCT_VERSION, 'started_at': datetime.now(timezone.utc).isoformat(),
              'target_seconds': seconds, 'scope': 'isolated local simulation HTTP; no user data or real robots',
              'cycles': 0, 'restarts': 0, 'errors': [], 'passed': False}
    server = worker = admin = operator = viewer = None
    readers, reader_stop = [], threading.Event()
    passwords = {name: secrets.token_urlsafe(24) for name in ('review_admin', 'review_operator', 'review_viewer')}
    reader_errors = []
    with tempfile.TemporaryDirectory(prefix='hrs-acceptance-') as temp:
        db = Path(temp) / 'fleet.sqlite3'
        try:
            def launch(first=False):
                nonlocal server, worker, admin, operator, viewer
                server = create_server(0, db)
                if first:
                    server.accounts.create('review_admin', passwords['review_admin'], 'admin', initial=True)
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                admin = Client(server.server_port).login('review_admin', passwords['review_admin'])
                if first:
                    for name, role in (('review_operator', 'operator'), ('review_viewer', 'viewer')):
                        admin.call('POST', '/api/users/create', {'name': name, 'password': passwords[name], 'role': role})
                operator = Client(server.server_port).login('review_operator', passwords['review_operator'])
                viewer = Client(server.server_port).login('review_viewer', passwords['review_viewer'])

            def start_readers():
                reader_stop.clear()
                def read_loop():
                    client = Client(server.server_port)
                    client.cookie, client.token = viewer.cookie, viewer.token
                    while not reader_stop.wait(.1):
                        try:
                            state = client.call('GET', '/api/state')
                            assert len(state['robots']) == 5 and not state['runtime_fault']
                            client.call('GET', '/api/logs?page=1')
                        except Exception as exc:
                            reader_errors.append(type(exc).__name__ + ': ' + str(exc))
                            return
                readers[:] = [threading.Thread(target=read_loop, daemon=True) for _ in range(2)]
                for thread in readers:
                    thread.start()

            def stop_readers():
                reader_stop.set()
                for thread in readers:
                    thread.join(timeout=10)
                    if thread.is_alive():
                        raise AssertionError('Background reader did not stop')

            def shutdown():
                nonlocal server, worker
                if server:
                    server.shutdown()
                    worker.join(timeout=10)
                    server.server_close()
                    server = worker = None

            launch(first=True)
            program = admin.call('POST', '/api/programs', {'name': '验收编排', 'steps': [
                {'action': 'CHEER', 'targets': ['bumi-04', 'bumi-05'], 'duration': .1},
                {'action': 'SWING', 'targets': ['bumi-01', 'bumi-02'], 'duration': .1}]})
            start_readers()
            last_progress = started
            while time.monotonic() - started < seconds:
                if reader_errors:
                    raise AssertionError(reader_errors[0])
                command = {'action': 'CHEER', 'targets': ['bumi-01', 'bumi-02'], 'duration': 5}
                rid = secrets.token_hex(16)
                first = admin.call('POST', '/api/command', command, request_id=rid)
                assert all(r['ok'] for r in first['results'])
                again = admin.call('POST', '/api/command', command, request_id=rid)
                assert again['replayed'] and first['at'] == again['at']
                conflict = operator.call('POST', '/api/command', command)
                assert all(not r['ok'] for r in conflict['results'])
                viewer.call('POST', '/api/stop-all', {}, expected=403)
                operator.call('POST', '/api/command', {'action': 'SWING', 'targets': ['bumi-03'], 'duration': 5})
                admin.call('POST', '/api/command', {**command, 'action': 'STOP'})
                operator.call('POST', '/api/command', {'action': 'STOP', 'targets': ['bumi-03'], 'duration': 1})
                receipt = admin.call('GET', '/api/requests?id=' + rid)
                assert receipt['status'] == 'succeeded'
                report['cycles'] += 1
                if report['cycles'] % 10 == 0:
                    start_id = secrets.token_hex(16)
                    admin.call('POST', '/api/run', {'id': program['id']}, request_id=start_id)
                    assert admin.call('POST', '/api/run', {'id': program['id']}, request_id=start_id)['replayed']
                    deadline = time.monotonic() + 5
                    while True:
                        current = admin.call('GET', '/api/state')['run']
                        if current['status'] != 'running':
                            assert current['status'] == 'completed'
                            break
                        if time.monotonic() > deadline:
                            raise AssertionError('Short simulation did not finish')
                        reader_stop.wait(.05)
                if report['cycles'] % 25 == 0:
                    backup = admin.call('GET', '/api/maintenance/backup')
                    plan = admin.call('POST', '/api/maintenance/restore-preview', backup)
                    admin.call('POST', '/api/maintenance/restore', {'token': plan['token']})
                    diagnostics = admin.call('GET', '/api/maintenance/diagnostics')
                    assert diagnostics['database_ok'] and diagnostics['worker_alive']
                if report['restarts'] == 0 and time.monotonic() - started > seconds / 2:
                    old_cookie = admin.cookie
                    stop_readers()
                    shutdown()
                    launch()
                    stale = Client(server.server_port)
                    stale.cookie = old_cookie
                    stale.call('GET', '/api/state', expected=401)
                    assert all(r['mode'] == '待机' for r in admin.call('GET', '/api/state')['robots'])
                    assert admin.call('POST', '/api/command', command, request_id=rid)['replayed']
                    assert all(r['mode'] == '待机' for r in admin.call('GET', '/api/state')['robots'])
                    report['restarts'] += 1
                    start_readers()
                if time.monotonic() - last_progress >= 20:
                    print(json.dumps({'elapsed_seconds': int(time.monotonic() - started), 'cycles': report['cycles'], 'restarts': report['restarts']}), flush=True)
                    last_progress = time.monotonic()
                reader_stop.wait(.1)
            stop_readers()
            if reader_errors:
                raise AssertionError(reader_errors[0])
            diagnostics = admin.call('GET', '/api/maintenance/diagnostics')
            assert diagnostics['database_ok'] and diagnostics['worker_alive'] and not diagnostics['runtime_fault']
            report['final_diagnostics'] = diagnostics
            report['passed'] = True
        except Exception as exc:
            report['errors'].append(type(exc).__name__ + ': ' + str(exc))
        finally:
            reader_stop.set()
            for thread in readers:
                thread.join(timeout=10)
            if server:
                if worker:
                    server.shutdown()
                    worker.join(timeout=10)
                server.server_close()
    report['elapsed_seconds'] = round(time.monotonic() - started, 2)
    report['http_counts'] = dict(Client.counts)
    report['source_sha256'] = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                               for name in ('server.py', 'accounts.py', 'maintenance.py', 'requests_log.py', 'runtime.py', 'product.py', 'operations.py', 'controls.py', 'links.py', 'static/workspace.js', 'static/app.js', 'static/index.html', 'static/style.css')}
    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': report['passed'], 'cycles': report['cycles'], 'elapsed_seconds': report['elapsed_seconds']}), flush=True)
    return report['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=int, default=300)
    parser.add_argument('--report', default='data/acceptance-report.json')
    args = parser.parse_args()
    if not 30 <= args.seconds <= 86400:
        parser.error('--seconds must be between 30 and 86400')
    sys.exit(0 if run(args.seconds, args.report) else 1)
