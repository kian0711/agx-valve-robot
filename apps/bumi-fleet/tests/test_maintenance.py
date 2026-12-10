import copy
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Fleet, FleetError, create_server
from accounts import Accounts
from maintenance import Maintenance, MaintenanceError
from runtime import DataDirectoryLock, protect_existing_database


def program(name='欢迎'):
    return {'name': name, 'steps': [{'targets': ['bumi-01'], 'action': 'CHEER', 'duration': 3}]}


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'fleet.sqlite3'
        self.fleet = Fleet(self.path)
        self.fleet.shutdown.set()
        self.fleet.worker.join()
        self.accounts = Accounts(self.path)
        self.accounts.create('administrator', secrets.token_urlsafe(24), 'admin', initial=True)
        self.maintenance = Maintenance(self.fleet, self.path)

    def tearDown(self):
        self.fleet.close()
        self.accounts.close()
        self.temp.cleanup()

    def test_export_and_restore_preserve_accounts_history_and_logs(self):
        saved = self.fleet.save_program(program())
        self.fleet.configure({'id': 'bumi-01', 'name': '展厅一号', 'ip': '192.0.2.10'})
        self.maintenance.save_site({'site_name': '测试展厅', 'customer': '测试客户'}, 'administrator')
        backup = self.maintenance.export()
        self.assertNotIn('users', backup)
        self.assertNotIn('logs', backup)
        digest = self.accounts.db.execute('SELECT digest FROM users').fetchone()[0]
        self.assertNotIn(digest, json.dumps(backup))
        self.fleet.save_program({**saved, 'name': '修改后的编排'})
        self.fleet.save_program(program('恢复时移除的编排'))
        self.fleet.configure({'id': 'bumi-01', 'name': '已改名'})
        self.fleet.start({'id': saved['id']})
        self.fleet.cancel()
        history_before = self.fleet.db.execute('SELECT payload FROM runs').fetchall()
        logs_before = self.fleet.db.execute('SELECT COUNT(*) FROM logs').fetchone()[0]
        report = self.maintenance.preview_restore(backup, 'administrator')
        self.assertEqual(report['removed'], 1)
        result = self.maintenance.restore(report['token'], 'administrator')
        self.assertEqual(self.fleet.robots['bumi-01']['name'], '展厅一号')
        self.assertEqual(self.fleet.get_program(saved['id'])['name'], '欢迎')
        self.assertGreater(self.fleet.get_program(saved['id'])['revision'], 2)
        self.assertEqual(self.accounts.db.execute('SELECT digest FROM users').fetchone()[0], digest)
        self.assertEqual(self.fleet.db.execute('SELECT payload FROM runs').fetchall(), history_before)
        self.assertGreater(self.fleet.db.execute('SELECT COUNT(*) FROM logs').fetchone()[0], logs_before)
        safety = json.loads((self.maintenance.backup_dir / result['safety_backup']).read_text(encoding='utf-8'))
        self.assertEqual(len(safety['programs']), 2)
        self.assertEqual(safety['devices'][0]['name'], '已改名')

    def test_rejects_account_injection_and_invalid_programs_before_mutation(self):
        saved = self.fleet.save_program(program())
        original = self.maintenance.export()
        bad = []
        data = copy.deepcopy(original); data['users'] = []; bad.append(data)
        data = copy.deepcopy(original); data['devices'][0]['owner'] = 'admin'; bad.append(data)
        data = copy.deepcopy(original); data['programs'][0]['steps'][0]['action'] = 'WALK'; bad.append(data)
        data = copy.deepcopy(original); data['devices'][0]['id'] = '../other'; bad.append(data)
        data = copy.deepcopy(original); data['schema_version'] = 99; bad.append(data)
        for data in bad:
            with self.subTest(data=data), self.assertRaises((MaintenanceError, FleetError)):
                self.maintenance.preview_restore(data, 'administrator')
        self.assertEqual(self.fleet.get_program(saved['id']), original['programs'][0])

    def test_token_bound_to_actor_one_use_and_current_configuration(self):
        backup = self.maintenance.export()
        report = self.maintenance.preview_restore(backup, 'administrator')
        with self.assertRaises(MaintenanceError):
            self.maintenance.restore(report['token'], 'someone_else')
        self.maintenance.restore(report['token'], 'administrator')
        with self.assertRaises(MaintenanceError):
            self.maintenance.restore(report['token'], 'administrator')
        report = self.maintenance.preview_restore(backup, 'administrator')
        self.fleet.save_program(program())
        with self.assertRaises(MaintenanceError):
            self.maintenance.restore(report['token'], 'administrator')

    def test_expired_confirmation_rejected(self):
        report = self.maintenance.preview_restore(self.maintenance.export(), 'administrator')
        self.maintenance.plans[report['token']]['expires'] = time.monotonic() - 1
        with self.assertRaises(MaintenanceError):
            self.maintenance.restore(report['token'], 'administrator')

    def test_running_actions_block_preview_and_confirm(self):
        backup = self.maintenance.export()
        report = self.maintenance.preview_restore(backup, 'administrator')
        self.fleet.command(program()['steps'][0])
        with self.assertRaises(MaintenanceError):
            self.maintenance.preview_restore(backup, 'administrator')
        with self.assertRaises(MaintenanceError):
            self.maintenance.restore(report['token'], 'administrator')

    def test_backup_io_failure_does_not_change_business_data(self):
        saved = self.fleet.save_program(program())
        backup = self.maintenance.export(); backup['programs'] = []
        report = self.maintenance.preview_restore(backup, 'administrator')
        self.maintenance.backup_dir.write_text('blocked', encoding='utf-8')
        with self.assertRaises(OSError):
            self.maintenance.restore(report['token'], 'administrator')
        self.assertEqual(self.fleet.get_program(saved['id']), saved)

    def test_sql_failure_rolls_back_all_restoration(self):
        saved = self.fleet.save_program(program())
        backup = self.maintenance.export()
        backup['programs'][0]['name'] = '新的名字'
        report = self.maintenance.preview_restore(backup, 'administrator')
        self.fleet.db.execute("CREATE TRIGGER reject_restore BEFORE INSERT ON programs BEGIN SELECT RAISE(ABORT, 'test'); END")
        self.fleet.db.commit()
        with self.assertRaises(sqlite3.Error):
            self.maintenance.restore(report['token'], 'administrator')
        self.assertEqual(self.fleet.get_program(saved['id']), saved)

    def test_diagnostics_excludes_personal_data_and_logs(self):
        self.fleet.configure({'id': 'bumi-01', 'name': 'SECRET-DEVICE', 'ip': '192.0.2.23'})
        self.maintenance.save_site({'site_name': 'SECRET-SITE', 'customer': 'SECRET-CUSTOMER'}, 'administrator')
        self.fleet.log('error', 'SECRET-RAW-LOG')
        report = self.maintenance.diagnostics()
        serialized = json.dumps(report)
        self.assertTrue(report['database_ok'])
        self.assertEqual(report['log_counts']['error'], 1)
        for secret in ('SECRET-', '192.0.2.23', 'administrator', self.temp.name):
            self.assertNotIn(secret, serialized)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'fleet.sqlite3'

    def tearDown(self):
        self.temp.cleanup()

    def test_duplicate_database_service_is_rejected_and_lock_releases(self):
        first = create_server(0, self.path)
        try:
            with self.assertRaises(RuntimeError):
                create_server(0, self.path)
        finally:
            first.server_close()
        second = create_server(0, self.path)
        second.server_close()

    def test_startup_backup_is_valid_and_preserves_original_accounts(self):
        first = create_server(0, self.path)
        first.accounts.create('administrator', secrets.token_urlsafe(24), 'admin', initial=True)
        first.server_close()
        protect_existing_database(self.path)
        backups = list((self.path.parent / 'startup-backups').glob('*.sqlite3'))
        self.assertEqual(len(backups), 1)
        with closing(sqlite3.connect(backups[0])) as db:
            self.assertEqual(db.execute('PRAGMA quick_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('SELECT name FROM users').fetchone()[0], 'administrator')
        protect_existing_database(self.path)
        self.assertEqual(len(list((self.path.parent / 'startup-backups').glob('*.sqlite3'))), 1)

    def test_corrupt_store_is_not_replaced_and_lock_released(self):
        original = b'not a SQLite database'
        self.path.write_bytes(original)
        with self.assertRaises(RuntimeError):
            create_server(0, self.path)
        self.assertEqual(self.path.read_bytes(), original)
        lock = DataDirectoryLock(self.path)
        lock.close()

    def test_upgrade_same_day_creates_a_distinct_backup(self):
        first = create_server(0, self.path)
        first.server_close()
        protect_existing_database(self.path)
        with patch('runtime.PRODUCT_VERSION', '0.4.99-test'):
            protect_existing_database(self.path)
        backups = list((self.path.parent / 'startup-backups').glob('*.sqlite3'))
        self.assertEqual(len(backups), 2)
        self.assertTrue(any('0.4.99-test' in p.name for p in backups))

    def test_failed_port_binding_releases_resources(self):
        first = create_server(0, self.path)
        other_path = self.path.parent / 'other.sqlite3'
        try:
            with self.assertRaises(OSError):
                create_server(first.server_port, other_path)
            retry = create_server(0, other_path)
            retry.server_close()
        finally:
            first.server_close()

    def test_worker_failure_stops_outputs_and_latches_control(self):
        with patch.object(Fleet, '_advance', side_effect=RuntimeError('do not expose this payload')):
            fleet = Fleet(self.path)
            try:
                fleet.worker.join(timeout=2)
                self.assertEqual(fleet.runtime_fault, 'RuntimeError')
                with self.assertRaises(FleetError):
                    fleet.command(program()['steps'][0])
                self.assertNotIn('do not expose', json.dumps(fleet.snapshot()))
            finally:
                fleet.close()


if __name__ == '__main__':
    unittest.main()
