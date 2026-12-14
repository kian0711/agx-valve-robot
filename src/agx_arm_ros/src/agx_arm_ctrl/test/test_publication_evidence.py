"""Real SDK decoder and publisher methods on synthetic records, no node initialization."""
from dataclasses import FrozenInstanceError
from inspect import signature
from math import ceil
import os
from time import perf_counter_ns, thread_time_ns
from types import SimpleNamespace as NS

import pytest

from pyAgxArm.protocols.can_protocol.drivers.core.table_driven import TableDriven
from pyAgxArm.protocols.can_protocol.drivers.nero.default.parser import Codec, ArmMsgFeedbackStatus
from agx_arm_ctrl.agx_arm_ctrl_single_node import AgxArmRosNode
from agx_arm_ctrl.effector.agx_gripper import AgxGripperWrapper
from agx_arm_ctrl.publication_evidence import PublicationEvidence
from agx_arm_bridge.arm_host_readonly import ReadOnlyArmHost
from agx_arm_bridge.arm_publication import ingest_publication


def decoder():
    # TableDriven reuses message instances. No bus, listener or SDK driver.
    parser = TableDriven(NS(add_variable=lambda _: None, increment=lambda _: None))
    parser._rx_map = {0x2A1: ("arm_status", ArmMsgFeedbackStatus, Codec().decode_2A1_status)}

    def parse(word, stamp):
        packet = NS(arbitration_id=0x2A1, timestamp=stamp,
                    data=bytearray([1, 0, 0, 0, 0, 0, word >> 8, word & 255]))
        return parser.parse_packet(packet)
    return parse


class Sink:
    def __init__(self):
        self.count = 0
        self.message = None

    def publish(self, msg):
        self.message = msg
        self.count += 1


class Detached:
    """Bind only existing data projection functions, never the driver lifecycle."""
    _float_to_ros_time = AgxArmRosNode._float_to_ros_time
    _get_gripper_joint_data = AgxArmRosNode._get_gripper_joint_data
    _publish_joint_states = AgxArmRosNode._publish_joint_states
    _publish_pose = AgxArmRosNode._publish_pose
    _publish_arm_status = AgxArmRosNode._publish_arm_status
    _publish_gripper_status = AgxArmRosNode._publish_gripper_status

    def __init__(self, word=0, enabled=True):
        self.publication_evidence = PublicationEvidence() if enabled else None
        self.arm_joint_names = [f"joint{i}" for i in range(1, 8)]
        self.arm_joint_count = 7
        self.calls = []
        self.status = decoder()(word, 20.4)
        self.motors = {i: NS(timestamp=20. + i / 100., msg=NS(velocity=i / 100., torque=.1))
                       for i in range(1, 8)}
        self.joints = NS(msg=[0.] * 7, timestamp=20.1, hz=50.)
        self.pose = NS(msg=[.1, .2, .3, 0., 0., 0.], timestamp=20.2, hz=50.)
        self.agx_arm = NS(get_joint_angles=lambda: self.get("angles", self.joints),
                          get_motor_states=lambda i: self.get(i, self.motors[i]),
                          get_flange_pose=lambda: self.get("pose", self.pose),
                          get_flange2tcp_pose=lambda p: self.get("convert", p),
                          get_arm_status=lambda: self.get("status", self.status))
        flags = NS(voltage_too_low=False, motor_overheating=False, driver_overcurrent=False,
                   driver_overheating=False, sensor_status=False, driver_error_status=False,
                   driver_enable_status=True, homing_status=False)
        self.grip = NS(timestamp=20.5, hz=50., msg=NS(value=.04, force=.1, foc_status=flags))
        fake = NS(_initialized=True, _effector=NS(get_gripper_status=lambda: self.get("grip", self.grip)))
        self.gripper = NS(is_ok=lambda: True, get_status=lambda: AgxGripperWrapper.get_status(fake))
        self._get_hand_joint_data = lambda: []
        self.joint_states_pub, self.tcp_pose_pub, self.arm_status_pub, self.gripper_status_pub = (
            Sink() for _ in range(4))

    def get(self, key, value):
        self.calls.append(key)
        return value

    def publish(self):
        self.calls.clear()
        observer = self.publication_evidence
        if observer is not None:
            observer.begin()
        self._publish_joint_states()
        self._publish_pose()
        self._publish_arm_status()
        self._publish_gripper_status()
        if observer is not None:
            observer.finish()
            return observer.latest

    def outputs(self):
        return [(s.count, s.message) for s in (self.joint_states_pub, self.tcp_pose_pub,
                                               self.arm_status_pub, self.gripper_status_pub)]


@pytest.mark.parametrize("word", [0, 1, 0x4000, 0x8080, 0xFFFF])
def test_real_decoder_word_and_unchanged_legacy_messages(word):
    assert signature(AgxArmRosNode.__init__).parameters["collect_feedback_evidence"].default is False
    old = Detached(word, enabled=False)
    new = Detached(word)
    assert old.publish() is None
    result = new.publish()
    assert new.outputs() == old.outputs()
    assert new.calls == old.calls == ["angles", *range(1, 8), "grip", "pose", "convert", "status", "grip"]
    assert all(n == 1 for n, _ in old.outputs())
    assert result.raw_error == word and result.bits_match is True
    assert new.arm_status_pub.message.err_status == result.status.err_status == 0
    assert result.joint_names == tuple(new.arm_joint_names + ["gripper"])
    assert result.motor_rx_s == tuple(20. + i / 100. for i in range(1, 8))
    assert (result.joint_aggregate_rx_s, result.flange_aggregate_rx_s,
            result.status_rx_s, result.gripper_rx_s) == (20.1, 20.2, 20.4, 20.5)
    with pytest.raises(FrozenInstanceError):
        result.raw_error = 10


def test_decoder_cache_must_not_change_old_evidence():
    parse = decoder()
    node = Detached()
    node.status = parse(1, 10.)
    first = node.publish()
    assert parse(0, 11.) is node.status
    second = node.publish()
    assert first.raw_error == 1 and second.raw_error == 0
    assert first.status.communication_status_joint[0]
    assert not second.status.communication_status_joint[0]
    assert "status" not in second.nonadvancing and 7 in second.nonadvancing
    parse(2, 9.)
    assert "status" in node.publish().nonadvancing


def test_missing_sources_are_not_reused_and_loss_retires_collection():
    node = Detached(1)
    node.publish()
    node.status = node.pose = node.grip = node.motors[3] = None
    result = node.publish()
    assert result.raw_error is result.status is result.bits_match is None
    assert result.joint_names == ()
    assert result.motor_rx_s[2:] == (None,) * 5
    assert result.flange_aggregate_rx_s is result.gripper_rx_s is None
    node.publication_evidence.retire()
    assert node.publish() is None


def test_bad_clock_and_disagreeing_bits_are_not_trusted():
    node = Detached(1)
    node.motors[3].timestamp = float("nan")
    node.status.msg.err_status.communication_status_joint_1 = False
    result = node.publish()
    assert not result.bits_match and result.raw_error == 1 and result.motor_rx_s[2] is None
    node.status.msg._err_code = True
    assert node.publish().raw_error is None


def test_observer_failure_does_not_interrupt_publication():
    class Broken:
        @property
        def timestamp(self):
            raise RuntimeError("diagnostic failed")
    node = Detached()
    node.publish()
    broken = Broken()
    broken.msg = node.motors[1].msg
    node.motors[1] = broken
    assert node.publish() is None
    assert node.publication_evidence.failures == 1
    assert all(n == 2 for n, _ in node.outputs())


@pytest.mark.parametrize("word", [0, 0x8080, 0x4001])
def test_bridge_has_no_timestamp_conversion_or_implicit_clear(word):
    result = Detached(word).publish()
    reader = ReadOnlyArmHost(lambda: 21_000_000_000, result.instance)
    full = dict(control_mode=1, control_mode_fresh=True, telemetry=dict(error=0, arm_status=0),
                status_ns=21_000_000_000, legacy_ok=True, supervised=True, chassis_clear=True)
    assert not ingest_publication(reader, result, full)
    view = reader.snapshot()
    assert view["arm/state"]["error"] == (word or None)
    assert not view["arm/state"]["ready"]
    assert all(not item["header"]["valid"] for item in view.values())
    _, obs = reader.read_input()
    assert obs.status_ns is obs.joints_ns is obs.tcp_ns is obs.grip_ns is obs.guard_ns is None
    assert not ingest_publication(reader, result, full) and reader.issue == "out_of_order"
    assert not ingest_publication(reader, None, full) and reader.issue == "closed"


def test_publication_cost(capsys):
    report = os.environ.get("ARM_PUBLICATION_TIMING") == "1"
    count = 3000 if report else 10
    pair = [Detached(enabled=False), Detached(enabled=True)]
    samples = [([], []), ([], [])]
    for i in range(count + 100):
        for index in (i % 2, 1 - i % 2):
            start = perf_counter_ns()
            before = thread_time_ns()
            pair[index].publish()
            used = thread_time_ns() - before
            wall = perf_counter_ns() - start
            if i >= 100:
                samples[index][0].append(used)
                samples[index][1].append(wall)
    assert pair[0].outputs() == pair[1].outputs()
    if report:
        with capsys.disabled():
            for enabled, clocks in enumerate(samples):
                for label, values in zip(("cpu", "wall"), clocks):
                    values.sort()
                    stats = [sum(values) / count] + [values[ceil(count * q / 100) - 1] for q in (50, 95, 99)]
                    print("on" if enabled else "off", label, "mean/p50/p95/p99 us",
                          [round(v / 1000, 2) for v in stats])
