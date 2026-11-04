import json
import unittest
from unittest.mock import Mock,patch
from valve_detector import boot_home
from agx_studio_common import boot_gate


class CANMaintenanceTests(unittest.TestCase):
    def paused(self,text,exists=True):
        hold=Mock();hold.exists.return_value=exists;hold.read_text.return_value=text
        boot=Mock();boot.read_text.return_value='current-boot\n'
        with patch.object(boot_home._paths,'config_file',return_value=hold),patch.object(boot_gate,'BOOT_ID',boot):
            return boot_home.auto_home_paused_for_can()
    def test_current_boot_is_paused(self):self.assertTrue(self.paused(json.dumps({'boot_id':'current-boot'})))
    def test_next_boot_does_not_inherit_pause(self):self.assertFalse(self.paused(json.dumps({'boot_id':'old-boot'})))
    def test_absent_hold_is_normal(self):self.assertFalse(self.paused('',False))
    def test_corrupt_hold_fails_closed(self):self.assertTrue(self.paused('{'))
    def control(self,done=False):
        c=boot_home.BootHome.__new__(boot_home.BootHome);c.web=Mock();c.offline_at=None
        c.web.bridge.recovery=dict(active=False,phase='done' if done else 'idle')
        c.web.bridge.arm_status.return_value=dict(telemetry={'fresh':True},travel_ready=done,execution_ready=done)
        c.completed=Mock();return c
    def test_pause_never_starts_automatic_recovery(self):
        c=self.control()
        with patch.object(boot_home,'boot_status',return_value={'phase':'waiting','ready':False}),patch.object(boot_home,'auto_home_paused_for_can',return_value=True):c.tick()
        c.web.bridge.recover_arm.assert_not_called();c.web.bridge.ensure_arm_ready.assert_not_called()
    def test_verified_manual_recovery_can_complete(self):
        c=self.control(True)
        with patch.object(boot_home,'boot_status',return_value={'phase':'waiting','ready':False}),patch.object(boot_home,'auto_home_paused_for_can',return_value=True):c.tick()
        c.completed.assert_called_once();c.web.bridge.recover_arm.assert_not_called()


if __name__=='__main__':unittest.main()
