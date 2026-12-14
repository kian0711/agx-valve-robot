"""No system changes. Replace every service, privileged and device call with a test double."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

import deploy_task_display as deploy

verify_listener = deploy.verify_listener
real_idle, real_wait = deploy.idle, deploy.wait_for
ORIGIN = 'http://192.168.30.10'
BASE = '''map $http_upgrade $agx_connection_upgrade { default upgrade; }
server {
    if ($host != $server_addr) { return 403; }
    if ($agx_source_ok = 0) { return 403; }
    location = /_login_check {
        internal;
        proxy_pass http://127.0.0.1:8098/check;
    }
}
'''


class DisplayTests(unittest.TestCase):
    def test_live_and_explicit(self):
        env = {'AGX_PUBLIC_WEB_ORIGINS': ORIGIN + ',http://192.168.30.11,http://127.0.0.1'}
        self.assertEqual(deploy.origins(env, ['192.168.30.10', '192.168.30.12', '127.0.0.1']), [ORIGIN])
        self.assertEqual(deploy.origins({}, ['192.168.30.10']), [])

    def test_pin_is_local_and_readonly(self):
        self.assertEqual(deploy.origins({}, ['192.168.30.10'], ORIGIN), [ORIGIN])
        self.assertFalse(deploy.origins({}, ['192.168.30.11'], ORIGIN))
        self.assertFalse(deploy.origins({}, ['127.0.0.1'], 'http://127.0.0.1'))
        deploy.apply(ORIGIN, BASE, 'candidate', self.directory, display_only=True)
        self.assertIn('AGX_TASK_DISPLAY_ONLY_ORIGIN=' + ORIGIN, self.drop.read_text())
        self.assertNotIn('AGX_PUBLIC_WEB_ORIGINS', self.drop.read_text())

    def test_restricted_routes(self):
        template = deploy.TEMPLATE.read_text()
        result = deploy.render(BASE, template, ORIGIN)
        self.assertEqual(result.count('if ($http_host != "192.168.30.10")'), 4)
        self.assertEqual(result.count('auth_request /_login_check;'), 4)
        self.assertEqual(result.count(f'proxy_pass http://127.0.0.1:{deploy.PORT};'), 3)
        self.assertTrue(result.endswith(BASE[BASE.index(deploy.ANCHOR):]))
        for site in (BASE * 2, result, BASE.replace('source_ok', 'other')):
            with self.assertRaises(RuntimeError):
                deploy.render(site, template, ORIGIN)
        with self.assertRaises(RuntimeError):
            deploy.render(BASE, template.replace('auth_request', '#'), ORIGIN)
        with self.assertRaises(ValueError):
            deploy.render(BASE, template, ORIGIN + '\n[Service]')

    def test_listener_ownership(self):
        for address, pid in [('0.0.0.0', 22), ('127.0.0.1', 23)]:
            item = f'LISTEN 0 5 {address}:{deploy.PORT} *:* users:("web",pid={pid},fd=5)'
            self.command.side_effect = ['22', item]
            with self.assertRaises(RuntimeError):
                verify_listener(ORIGIN)

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.site = self.directory / 'site'
        self.site.write_text(BASE)
        self.drop = self.directory / 'drop'
        stack.enter_context(patch.object(deploy, 'SITE', self.site))
        stack.enter_context(patch.object(deploy, 'DROP', self.drop))
        for method in ('admin', 'command', 'reload', 'validate_site', 'verify_listener',
                       'denied', 'idle', 'replace_site', 'wait_for'):
            setattr(self, method, stack.enter_context(patch.object(deploy, method)))
        self.replace_site.side_effect = lambda old, new, source: self.site.write_text(source.read_text())

    def run_apply(self):
        deploy.apply(ORIGIN, BASE, 'candidate', self.directory)

    def test_no_privileges(self):
        self.admin.side_effect = PermissionError()
        with self.assertRaises(PermissionError):
            self.run_apply()
        self.assertFalse(self.drop.exists())
        self.reload.assert_not_called()
        self.replace_site.assert_not_called()

    def test_busy(self):
        self.idle.side_effect = RuntimeError('busy')
        with self.assertRaises(RuntimeError):
            self.run_apply()
        self.admin.assert_not_called()
        self.reload.assert_not_called()

    def test_web_failure_never_retries(self):
        self.reload.side_effect = RuntimeError('hold')
        with self.assertRaises(RuntimeError):
            self.run_apply()
        self.reload.assert_called_once_with(['web'])
        self.replace_site.assert_not_called()
        self.assertFalse(self.drop.exists())

    def test_proxy_failure_restores_site(self):
        self.wait_for.side_effect = [None, RuntimeError('proxy')]
        with self.assertRaises(RuntimeError):
            self.run_apply()
        self.assertEqual(self.site.read_text(), BASE)
        self.assertFalse(self.drop.exists())
        self.assertEqual(self.replace_site.call_count, 2)
        self.assertEqual(self.admin.call_args_list[-1], call('systemctl', 'reload', 'nginx'))
        self.reload.assert_called_once_with(['web'])

    def test_resume_does_not_restart_or_reload_web(self):
        with patch.object(deploy, 'check_resume') as verified:
            deploy.apply(ORIGIN, BASE, 'candidate', self.directory, display_only=True, resume=True)
        verified.assert_called_once_with(ORIGIN, True)
        self.reload.assert_not_called()
        self.assertNotIn(call('systemctl', 'restart', deploy.LOGIN), self.admin.call_args_list)
        self.assertIn(call('systemctl', 'reload', 'nginx'), self.admin.call_args_list)
        self.assertIn('AGX_TASK_DISPLAY_ONLY_ORIGIN=' + ORIGIN, self.drop.read_text())

    def test_resume_wrong_origin(self):
        with patch.object(deploy, 'web_environment', return_value={'AGX_TASK_DISPLAY_ORIGIN': ORIGIN}):
            with self.assertRaises(RuntimeError):
                deploy.apply(ORIGIN, BASE, 'candidate', self.directory, display_only=True, resume=True)
        self.reload.assert_not_called()
        self.replace_site.assert_not_called()
        self.assertFalse(self.drop.exists())

    def test_resume_listener_failure_rolls_back(self):
        self.verify_listener.side_effect = [None, RuntimeError('new listener')]
        with patch.object(deploy, 'check_resume'), self.assertRaises(RuntimeError):
            deploy.apply(ORIGIN, BASE, 'candidate', self.directory, display_only=True, resume=True)
        self.assertEqual(self.site.read_text(), BASE)
        self.assertFalse(self.drop.exists())
        self.reload.assert_not_called()

    def test_transient_http_and_busy_arm(self):
        self.command.side_effect = ['connection', '']
        with patch.object(deploy, 'wait_for', real_wait), patch.object(deploy.time, 'sleep'), \
                patch.object(deploy, 'web_environment', return_value={}), \
                patch.object(deploy, 'idle_snapshot', side_effect=RuntimeError('busy')) as snapshot:
            with self.assertRaisesRegex(RuntimeError, 'busy'):
                real_idle()
            snapshot.assert_called_once()
        self.assertEqual(self.command.call_count, 2)

    def test_persistent_connection_blocks_maintenance(self):
        self.command.return_value = 'connection'
        with patch.object(deploy, 'wait_for', real_wait), patch.object(deploy.time, 'sleep'), \
                patch.object(deploy, 'idle_snapshot') as snapshot:
            with self.assertRaisesRegex(RuntimeError, 'Active web connections'):
                real_idle()
            snapshot.assert_not_called()

    def test_install(self):
        self.run_apply()
        self.assertIn('AGX_TASK_DISPLAY_ORIGIN=' + ORIGIN, self.drop.read_text())
        self.assertEqual(self.site.read_text(), 'candidate')
        self.reload.assert_called_once_with(['web'])
        self.assertEqual(self.verify_listener.call_count, 2)
        self.assertIn(call('systemctl', 'restart', deploy.LOGIN), self.admin.call_args_list)


if __name__ == '__main__':
    unittest.main()
