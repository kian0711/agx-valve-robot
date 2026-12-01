"""Bounded cold-start fault recovery; never enable or command a joint here."""
import math
import time

DRIVER_FAULTS = ('voltage_too_low', 'motor_overheating', 'driver_overcurrent',
                 'driver_overheating', 'collision_status', 'driver_error_status',
                 'stall_status')


def disabled_stationary_sample(arm):
    joints = arm.get_joint_angles()
    if joints is None or joints.hz < 10 or len(joints.msg) != 7:
        raise RuntimeError('boot recovery requires fresh seven-joint feedback')
    q = list(joints.msg)
    if not all(math.isfinite(x) for x in q):
        raise RuntimeError('boot recovery received invalid joint angles')
    for i in range(1, 8):
        driver = arm.get_driver_states(i)
        if driver is None or driver.hz < 10:
            raise RuntimeError('boot recovery requires all seven driver reports')
        flags = driver.msg.foc_status
        if flags.driver_enable_status or any(getattr(flags, f) for f in DRIVER_FAULTS):
            raise RuntimeError('boot recovery requires disabled, fault-free joint drivers')
    return q


def recover_boot_communication(arm, guard):
    """Clear only a 0x5 latch once, then revalidate disabled stable feedback.

    Used only by the guarded cold-start entry. Failure propagates before enable.
    A renewed/persistent fault is never retried or ignored.
    """
    if guard is None:
        raise RuntimeError('boot recovery requires the chassis guard')
    status = arm.get_arm_status()
    if status is None or status.hz < 10:
        raise RuntimeError('boot recovery requires fresh status')
    if status.msg.arm_status != 5:
        return
    guard()
    first = disabled_stationary_sample(arm)
    time.sleep(.5)
    second = disabled_stationary_sample(arm)
    if max(abs(a-b) for a,b in zip(first, second)) > .001:
        raise RuntimeError('arm moving before boot fault clear')
    guard()
    arm.clear_joint_error(255)
    print('COLD_BOOT_STAGE communication_latch_clear_once', flush=True)
    time.sleep(1.)
    status = arm.get_arm_status()
    if status is None or status.hz < 10 or status.msg.arm_status not in (0, 6):
        raise RuntimeError('communication fault persists after single boot clear')
    # Clearing a fault can refresh previously frozen position data. Validate
    # the refreshed positions, not the pre-clear cached angles, before enabling.
    first = disabled_stationary_sample(arm)
    time.sleep(.5)
    second = disabled_stationary_sample(arm)
    if max(abs(a-b) for a,b in zip(first, second)) > .001:
        raise RuntimeError('arm moving after boot fault clear')
    guard()
