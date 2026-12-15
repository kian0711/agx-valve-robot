import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from valve_detector import boot_home as m
from agx_studio_common import boot_gate as gate


class BootHomeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for name in ('CONFIG','STATE','BOOT_ID'):
            for module in (m, gate):
                p = patch.object(module,name,root/name)
                p.start(); self.addCleanup(p.stop)
        m.CONFIG.write_text(json.dumps({'enabled':True,'username':'user','password':'secret'}))
        m.BOOT_ID.write_text('boot-1')
        self.arm = {'telemetry':{'fresh':True,'moveit':True,'arm_jog_ready':True},
                    'travel_ready':False,'execution_ready':True}
        self.bridge = Mock()
        self.bridge.announce_boot_home.return_value = {'interface_accepted':True}
        self.bridge.arm_status.return_value = self.arm
        self.bridge.recovery = {'active':False,'phase':'idle','message':'idle'}
        self.bridge.node.workflow = NS(active=False,prepared=False)
        self.bridge.chassis_state.return_value = {'connected':True,'nav_serial':{'active':False},
            'estop':{'available':True,'active':False}}
        web = NS(bridge=self.bridge,active_job=Mock(return_value=None),
            ops=NS(queue_status=Mock(return_value={'state':'idle'})))
        self.home = m.BootHome(web)

    def test_new_boot_requires_homing(self):
        self.home.save('ready','done')
        m.BOOT_ID.write_text('boot-2')
        with self.assertRaises(ValueError): m.require_boot_home()
        self.home.tick()
        self.bridge.recover_arm.assert_called_once()

    def test_web_restart_does_not_interrupt_later_arm_work(self):
        self.home.save('ready','done')
        self.home.tick()
        self.bridge.recover_arm.assert_not_called()

    def test_software_done_does_not_release_without_real_stow(self):
        self.home.attempted = True
        self.bridge.recovery['phase'] = 'done'
        self.home.tick()
        self.assertFalse(m.boot_status()['ready'])

    def test_real_completed_home_releases_gate(self):
        self.bridge.recovery['phase'] = 'done'
        self.arm['travel_ready'] = True
        self.home.tick()
        self.assertTrue(m.boot_status()['ready'])
        self.bridge.announce_boot_home.assert_called_once()
        self.home.tick()
        self.bridge.announce_boot_home.assert_called_once()

    def test_voice_failure_never_blocks_verified_home(self):
        self.arm['travel_ready'] = True
        self.bridge.announce_boot_home.side_effect = TimeoutError('audio offline')
        self.home.tick()
        self.assertTrue(m.boot_status()['ready'])
        self.assertFalse(m.boot_status()['voice']['interface_accepted'])

    def test_estop_prevents_automatic_motion(self):
        self.bridge.chassis_state.return_value['estop']['active'] = True
        self.home.tick()
        self.bridge.recover_arm.assert_not_called()

    def test_planning_warmup_does_not_restart_healthy_boot(self):
        self.arm['telemetry'].update(moveit=False,joints={f'joint{i}':0 for i in range(1,8)})
        self.arm['joint_limits_deg']={f'joint{i}':[-90,90] for i in range(1,8)}
        self.home.tick()
        self.bridge.recover_arm.assert_not_called()
        self.assertEqual(m.boot_status()['phase'],'waiting')

    def test_planning_warmup_timeout_uses_normal_recovery(self):
        self.arm['telemetry'].update(moveit=False,joints={f'joint{i}':0 for i in range(1,8)})
        self.arm['joint_limits_deg']={f'joint{i}':[-90,90] for i in range(1,8)}
        self.home.planning_wait_at=10
        with patch.object(m.time,'monotonic',return_value=36):self.home.tick()
        self.bridge.recover_arm.assert_called_once()

    def test_failed_alignment_reports_axes_once_and_never_enables(self):
        self.arm['joint_limits_deg'] = {f'joint{i}': [-90, 90] for i in range(1,8)}
        q = {k: 0. for k in self.arm['joint_limits_deg']}
        q.update(joint2=-1.61, joint5=1.60)
        self.arm['telemetry']['joints'] = q
        self.home.tick()
        first = m.boot_status()
        self.assertEqual('failed', first['phase'])
        self.assertEqual(set(first['excess_deg']), {'joint2', 'joint5'})
        self.assertIn('J5', first['message'])
        self.home.tick()
        self.assertEqual(first, m.boot_status())
        self.bridge.node.arm.submit.assert_not_called()
        self.bridge.recover_arm.assert_not_called()

    def test_failure_is_not_repeated_automatically(self):
        self.bridge.recover_arm.side_effect = ValueError('fault')
        self.home.tick(); self.home.tick()
        self.assertEqual(self.bridge.recover_arm.call_count,1)
        self.assertEqual(m.boot_status()['phase'],'failed')

    def test_already_stowed_obtains_ack_without_motion(self):
        self.arm['travel_ready'] = True
        self.home.tick()
        self.bridge.ensure_arm_ready.assert_called_once_with(_recovery=True)
        self.bridge.recover_arm.assert_not_called()
        self.assertTrue(m.boot_status()['ready'])

    def test_power_loss_requires_new_verification(self):
        self.home.save('ready','done')
        self.arm['telemetry']['fresh'] = False
        with patch.object(m.time,'monotonic',side_effect=[10,10,16,16]):
            self.home.tick(); self.home.tick()
        self.assertFalse(m.boot_status()['ready'])

    def test_power_cycle_after_failed_return_allows_new_attempt(self):
        self.home.save('failed','fault')
        self.home.attempted = True
        self.arm['telemetry']['fresh'] = False
        with patch.object(m.time,'monotonic',side_effect=[10,10,16,16]):
            self.home.tick(); self.home.tick()
        self.arm['telemetry']['fresh'] = True
        self.home.tick()
        self.bridge.recover_arm.assert_called_once()


if __name__ == '__main__': unittest.main()
