"""Validate installed SDK mode structure without creating a CAN connection."""
from pyAgxArm.protocols.can_protocol.drivers.nero.versions.v120.driver import Driver

mode=Driver._MSG_ModeCtrl()
mode.ctrl_mode=mode.Enums.CtrlMode.CAN_CTRL
mode.move_mode=255
mode.enable_can_push=mode.Enums.CanActiveMsgReporting.ENABLE
assert int(mode.ctrl_mode)==1 and mode.move_mode==255 and int(mode.enable_can_push)==1
print('Installed v120 SDK accepts CAN=1, unchanged motion=255, feedback push=1; no connection created')
