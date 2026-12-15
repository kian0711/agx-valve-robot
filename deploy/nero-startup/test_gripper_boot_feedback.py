"""Read-only Nero boot checks. No CAN or ROS access."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import gripper_boot_check as boot


def check(samples, stamps=None):
    grip = Mock()
    grip.get_gripper_status.side_effect = [
        SimpleNamespace(timestamp=x) for x in
        (stamps if stamps is not None else [99.8 + i * .01 for i in range(12)])]
    read = Mock(side_effect=samples)
    with patch.object(boot.time, 'sleep'), patch.object(boot.time, 'time', return_value=100.):
        result = boot.verify_drive(Mock(), grip, read, [0.] * 7)
    assert all(m[0] == 'get_gripper_status' for m in grip.method_calls)
    return result[0]


def sample(enabled=False, width=0., force=0.):
    return dict(enabled=enabled, width_mm=width, force_n=force)


def test_forwarded_zeros_never_prove_power_or_closed_position():
    assert check([sample()] * 12) == 'unconfirmed'


def test_disabled_with_real_width_is_not_enabled():
    assert check([sample(width=3.)] * 12) == 'standby'


def test_enabled_zero_width_can_be_a_healthy_closed_gripper():
    assert check([sample(True)] * 3) == 'ready'


def test_transient_enable_is_not_enough():
    assert check([sample(True), sample(True), sample()] * 4) == 'standby'


def test_delayed_valid_feedback_is_accepted():
    assert check([sample()] * 9 + [sample(True)] * 3) == 'ready'


@pytest.mark.parametrize('stamp', [90., 102., float('nan'), 99.8])
def test_stale_or_repeated_timestamp_never_accepted(stamp):
    with pytest.raises(RuntimeError, match='时间戳'):
        check([sample(True)] * 3, [99.8, stamp, 99.99])


def test_fault_during_sampling_propagates():
    with pytest.raises(RuntimeError, match='fault'):
        check([sample(True), RuntimeError('fault')])


def test_nonfinite_effort_fails():
    with pytest.raises(RuntimeError, match='反馈无效'):
        check([sample(True, force=float('nan'))])
