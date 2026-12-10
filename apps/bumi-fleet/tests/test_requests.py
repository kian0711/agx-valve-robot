import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Fleet, FleetError
from requests_log import RequestLog, RequestError


def action(kind='CHEER'):
    return {'action': kind, 'targets': ['bumi-01'], 'duration': 30}


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'fleet.sqlite3'
        self.start()

    def start(self):
        self.fleet = Fleet(self.path)
        self.fleet.shutdown.set()
        self.fleet.worker.join()
        self.journal = RequestLog(self.fleet)

    def tearDown(self):
        self.fleet.close()
        self.temp.cleanup()

    def execute(self, request_id, payload=None, actor='alice'):
        payload = action() if payload is None else payload
        return self.journal.execute(actor, request_id, '/api/command', payload,
                                    lambda: self.fleet.command(payload, 'manual-' + actor, actor), (FleetError,))

    def test_duplicate_command_returns_same_receipt_without_new_effect(self):
        rid = secrets.token_hex(16)
        first = self.execute(rid)[1]
        deadline = self.fleet.robots['bumi-01']['until']
        second = self.execute(rid)[1]
        self.assertFalse(first['replayed'])
        self.assertTrue(second['replayed'])
        self.assertEqual(first['at'], second['at'])
        self.assertEqual(self.fleet.robots['bumi-01']['until'], deadline)
        self.assertEqual(self.fleet.db.execute("SELECT COUNT(*) FROM logs WHERE kind='command'").fetchone()[0], 1)

    def test_simultaneous_duplicates_dispatch_once(self):
        rid, barrier, results, errors = secrets.token_hex(16), threading.Barrier(5), [], []
        def worker():
            try:
                barrier.wait(timeout=3)
                results.append(self.execute(rid))
            except Exception as exc:
                errors.append(exc)
        workers = [threading.Thread(target=worker) for _ in range(5)]
        for thread in workers:
            thread.start()
        for thread in workers:
            thread.join(timeout=5)
        self.assertFalse(errors)
        self.assertEqual(len(results), 5)
        self.assertEqual(sum(not result[1]['replayed'] for result in results), 1)
        self.assertEqual(self.fleet.db.execute('SELECT COUNT(*) FROM requests').fetchone()[0], 1)

    def test_reused_identifier_with_different_payload_rejected(self):
        rid = secrets.token_hex(16)
        self.execute(rid)
        with self.assertRaises(RequestError):
            self.execute(rid, action('DANCE'))
        self.assertEqual(self.fleet.robots['bumi-01']['mode'], '欢呼')

    def test_receipt_survives_restart_without_replaying_motion(self):
        rid = secrets.token_hex(16)
        self.execute(rid)
        self.fleet.close()
        self.start()
        self.assertTrue(self.execute(rid)[1]['replayed'])
        self.assertEqual(self.fleet.robots['bumi-01']['mode'], '待机')

    def test_interrupted_pending_record_is_never_reexecuted(self):
        rid = secrets.token_hex(16)
        self.execute(rid)
        with self.fleet.db:
            self.fleet.db.execute("UPDATE requests SET status='pending',response=NULL WHERE request_id=?", (rid,))
        self.fleet.close()
        self.start()
        self.assertEqual(self.journal.find('alice', rid)['status'], 'uncertain')
        with self.assertRaises(RequestError):
            self.execute(rid)
        self.assertEqual(self.fleet.robots['bumi-01']['mode'], '待机')

    def test_exception_after_effect_remains_uncertain_without_retry(self):
        rid, calls = secrets.token_hex(16), []
        def broken_operation():
            calls.append(1)
            self.fleet.command(action())
            raise RuntimeError('simulated lost result')
        with self.assertRaises(RuntimeError):
            self.journal.execute('alice', rid, '/api/command', action(), broken_operation, (FleetError,))
        self.assertEqual(self.journal.find('alice', rid)['status'], 'uncertain')
        with self.assertRaises(RequestError):
            self.execute(rid)
        self.assertEqual(calls, [1])

    def test_rejected_request_is_durable_and_other_users_cannot_read_it(self):
        rid = secrets.token_hex(16)
        code, body = self.execute(rid, {'action': 'INVALID'})
        self.assertEqual(code, 400)
        self.assertEqual(self.journal.find('alice', rid)['status'], 'rejected')
        self.assertEqual(self.execute(rid, {'action': 'INVALID'})[1]['error'], body['error'])
        with self.assertRaises(RequestError):
            self.journal.find('bob', rid)

    def test_duplicate_program_save_does_not_create_extra_program(self):
        data = {'name': '示例', 'steps': [action()]}
        rid = secrets.token_hex(16)
        for _ in range(2):
            self.journal.execute('alice', rid, '/api/programs', data, lambda: self.fleet.save_program(data), (FleetError,))
        self.assertEqual(self.fleet.db.execute('SELECT COUNT(*) FROM programs').fetchone()[0], 1)

    def test_manual_ownership_blocks_other_session_until_expiry(self):
        self.fleet.command(action(), 'session-a', 'alice')
        blocked = self.fleet.command(action('DANCE'), 'session-b', 'bob')
        self.assertFalse(blocked['results'][0]['ok'])
        self.assertEqual(self.fleet.robots['bumi-01']['owner_label'], '手动 · alice')
        self.assertTrue(self.fleet.command(action('SHAKE'), 'session-a', 'alice')['results'][0]['ok'])
        self.fleet.robots['bumi-01']['until'] = time.monotonic() - 1
        self.fleet._advance()
        self.assertIsNone(self.fleet.robots['bumi-01']['owner'])
        self.assertTrue(self.fleet.command(action('DANCE'), 'session-b', 'bob')['results'][0]['ok'])

    def test_manual_ownership_releases_on_stop_offline_and_fault(self):
        for change in ({'online': False}, {'alarm': '模拟电机故障'}, {'battery': 10}):
            self.fleet.configure({'id': 'bumi-01', 'online': True, 'alarm': '', 'battery': 80})
            self.fleet.command(action(), 'session-a', 'alice')
            self.fleet.configure({'id': 'bumi-01', **change})
            self.assertIsNone(self.fleet.robots['bumi-01']['owner'])
        self.fleet.configure({'id': 'bumi-01', 'online': True, 'alarm': '', 'battery': 80})
        self.fleet.command(action(), 'session-a', 'alice')
        self.fleet.command(action('STOP'), 'session-a', 'alice')
        self.assertIsNone(self.fleet.robots['bumi-01']['owner'])


if __name__ == '__main__':
    unittest.main()
