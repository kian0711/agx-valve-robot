"""Offline checks for live callback wiring. No ROS node or device access."""
from pathlib import Path
import sys
from types import SimpleNamespace
import time
from unittest.mock import Mock

import cv2
import pytest
from std_srvs.srv import Trigger

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[2] / "agx_studio_common"))
from replay_vision import messages
from valve_perception.async_camera import AsyncCamera, calibration


@pytest.fixture
def camera():
    node = Mock()
    obj = AsyncCamera(node, "async-rgbd", clock=lambda: 20_000_000_000, wall=lambda: 100_000_000_000)
    image = cv2.imread(str(HERE.parents[2] / "valve_detector/test/valve_scene_regression.jpg"))
    msgs = messages(cv2.resize(image, (640, 480)))
    for msg in msgs:
        msg.header.frame_id = obj.frame
        msg.header.stamp.sec = 100
    yield obj, *msgs
    obj.close()


def drain(obj):
    until = time.monotonic() + 10
    while obj.worker and obj.worker.stats()["active"]:
        assert time.monotonic() < until
        obj.poll()
        time.sleep(.001)


@pytest.mark.parametrize("mode", ["async-rgb", "async-rgbd"])
def test_camera_delivery(camera, mode):
    obj, info, depth, color = camera
    obj.mode = mode
    obj.on_depth(depth)
    obj.on_depth_info(info)
    obj.on_info(info)
    obj.on_image(color)
    drain(obj)
    assert obj.depth_logged == (mode == "async-rgbd")
    assert obj.worker.stats()["completed"] == 1
    obj.node.annotated_pub.publish.assert_called_once()
    obj.node.json_pub.publish.assert_called_once()
    obj.node.detection_pub.publish.assert_called_once()
    assert not obj.query(None, Trigger.Response()).success


def test_mismatch_and_silence(camera):
    obj, info, depth, color = camera
    obj.on_info(info)
    depth.header.frame_id = "camera_depth_optical_frame"
    obj.on_depth(depth)
    assert obj.worker is None
    obj.on_info(info)
    obj.on_image(color)
    obj.wall = lambda: 101_000_000_000
    drain(obj)
    obj.node.detection_pub.publish.assert_not_called()
    assert not obj.query(None, Trigger.Response()).success


def test_recalibration_retires_inflight(camera):
    obj, info, depth, color = camera
    obj.on_info(info)
    instance = obj.instance
    obj.on_image(color)
    info.k[0] += 1
    obj.on_info(info)
    assert instance != obj.instance
    obj.node.detection_pub.publish.assert_not_called()
    info.k[0] = float("nan")
    with pytest.raises(ValueError):
        calibration(info)
    obj.on_info(info)
    assert obj.worker is None


def test_ambiguous_source(camera):
    obj, info, depth, color = camera
    obj.subs = [SimpleNamespace(topic_name="/camera/color/image_raw")]
    peer = SimpleNamespace(node_name="camera", node_namespace="/camera", endpoint_gid=[2, 1])
    obj.node.get_publishers_info_by_topic.return_value = [peer]
    obj.check_sources()
    obj.on_info(info)
    obj.on_image(color)
    obj.node.get_publishers_info_by_topic.return_value = [peer, peer]
    obj.check_sources()
    obj.on_info(info)
    assert obj.worker is None
    obj.node.json_pub.publish.assert_not_called()


def test_unknown_mode_and_presets(camera):
    obj, *_ = camera
    with pytest.raises(ValueError):
        AsyncCamera(obj.node, "unknown")
    with pytest.raises(ValueError):
        obj.connect()

def test_unregistered_calibration(camera):
    from copy import deepcopy
    obj, info, depth, color = camera
    other = deepcopy(info)
    other.k[0] *= .9
    obj.on_info(info)
    obj.on_depth_info(other)
    obj.on_depth(depth)
    assert obj.worker is None
    assert not obj.query(None, Trigger.Response()).success
