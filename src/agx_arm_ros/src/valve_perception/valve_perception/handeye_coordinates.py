"""Read-only camera point conversion using the supplied 2026-09-18 calibration.

Use measured joints for the flange FK, never the planned controller position.
The camera's internal optical transform is read from its running TF publisher.
"""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.handeye_coordinates')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
from collections import deque
import json
import math
import os
from pathlib import Path
import threading
import time

import numpy as np

TRANSLATION = (0.085777106613599, -0.033877382900866, 0.044399312533073)
QUATERNION = (0.558857738263149, -0.006002354978639, 0.829241671766736, 0.000499923611251)
CALIBRATION_ID = 'eye_in_hand_2026-09-18'
DEFAULT_BASE_CORRECTION_MM = (38.2, -17.8, 100.0)


class BaseFrameCorrection:
    """A measured base_link translation after the hand-eye transform."""

    def __init__(self, path=str(_paths.config_file('handeye-correction.json'))):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.offset_mm = list(DEFAULT_BASE_CORRECTION_MM)
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding='utf-8'))
            self.offset_mm = self._validate(data['offset_mm'])

    @staticmethod
    def _validate(values):
        if not isinstance(values, list) or len(values) != 3:
            raise ValueError('基座补偿必须包含 X、Y、Z 三个数值（mm）')
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(value) or abs(value) > 300 for value in values):
            raise ValueError('每轴基座补偿须为 -300 至 300 mm 的有限数值')
        return [float(value) for value in values]

    def snapshot(self):
        with self.lock:
            return {'offset_mm': list(self.offset_mm), 'frame_id': 'base_link',
                    'calibration_id': CALIBRATION_ID}

    def save(self, values):
        offset = self._validate(values)
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_name(self.path.name + '.tmp')
            try:
                temporary.write_text(json.dumps({'offset_mm': offset}, ensure_ascii=False) + '\n', encoding='utf-8')
                os.replace(temporary, self.path)
            finally:
                temporary.unlink(missing_ok=True)
            self.offset_mm = offset
        return self.snapshot()

    def apply(self, point):
        with self.lock:
            offset = list(self.offset_mm)
        return [float(point[i]) + offset[i] / 1000 for i in range(3)], offset


def rigid_transform(translation, quaternion):
    t = np.asarray(translation, dtype=float)
    q = np.asarray(quaternion, dtype=float)
    if t.shape != (3,) or q.shape != (4,) or not np.isfinite(t).all() or not np.isfinite(q).all():
        raise ValueError('变换参数无效')
    norm = np.linalg.norm(q)
    if norm < 1e-9:
        raise ValueError('旋转四元数无效')
    x, y, z, w = q / norm
    m = np.eye(4)
    m[:3, :3] = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                 [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                 [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
    m[:3, 3] = t
    return m


def camera_point_to_base(point, base_to_flange, camera_to_optical):
    """Matrices map child coordinates to parent; input/output lengths are metres."""
    p = np.asarray(point, dtype=float)
    a, b = np.asarray(base_to_flange, dtype=float), np.asarray(camera_to_optical, dtype=float)
    if p.shape != (3,) or a.shape != (4, 4) or b.shape != (4, 4):
        raise ValueError('坐标或变换维度无效')
    if not all(np.isfinite(v).all() for v in (p, a, b)):
        raise ValueError('坐标或变换含非有限值')
    return (a @ rigid_transform(TRANSLATION, QUATERNION) @ b @ np.r_[p, 1.])[:3].tolist()


class StableArmWindow:
    def __init__(self):
        self.samples = deque(maxlen=80)
        self.lock = threading.Lock()

    def add(self, joints, healthy, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            if not healthy or len(joints) != 7 or not all(math.isfinite(v) for v in joints):
                self.samples.clear()
            else:
                self.samples.append((now, tuple(joints)))

    def check(self, duration, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            samples = list(self.samples)
        if not samples or now-samples[-1][0] > .3 or now-samples[0][0] < duration:
            raise ValueError('请保持机械臂静止约 4 秒后重新取值')
        start = max(i for i, s in enumerate(samples) if s[0] <= now-duration)
        selected = samples[start:]
        if any(b[0]-a[0] > .35 for a, b in zip(selected, selected[1:])):
            raise ValueError('机械臂反馈中断，请重新取值')
        if any(max(s[1][i] for s in selected)-min(s[1][i] for s in selected) > .002 for i in range(7)):
            raise ValueError('取样期间机械臂移动，请停稳后重新取值')
        return selected[-1][1]


class CameraArmCoordinates:
    def __init__(self, node, arm, correction_path=str(_paths.config_file('handeye-correction.json'))):
        from tf2_ros import Buffer, TransformListener
        self.arm = arm
        self.correction = BaseFrameCorrection(correction_path)
        self.buffer = Buffer()
        self.listener = TransformListener(self.buffer, node)
        self.stable = StableArmWindow()
        self.timer = node.create_timer(.1, self.capture)

    def capture(self):
        s = self.arm.telemetry
        names = [f'joint{i}' for i in range(1, 8)]
        joints = s.get('joints', {})
        healthy = (time.monotonic()-self.arm.joints_at < .3
                   and time.monotonic()-self.arm.status_at < .3
                   and self.arm.status is not None and not self.arm.status.err_status
                   and not any(self.arm.status.communication_status_joint)
                   and not self.arm.teach_active and not self.arm.teach_pending
                   and not self.arm.busy and not self.arm.hold_active
                   and not s.get('controller_active')
                   and all(name in joints for name in names))
        self.stable.add([joints.get(name, float('nan')) for name in names], healthy)

    def convert(self, xyz):
        import rclpy
        try:
            self.capture()
            joints = self.stable.check(float(xyz['window_s'])+.3)
            source = str(xyz['frame_id'])
            if not source:
                raise ValueError('相机坐标系未声明')
            # Only the camera-internal transform is used from TF. The arm's
            # transform comes from actual feedback, even after cancelled motion.
            optical = self.buffer.lookup_transform('camera_link', source, rclpy.time.Time())
            t, q = optical.transform.translation, optical.transform.rotation
            camera_to_optical = rigid_transform((t.x, t.y, t.z), (q.x, q.y, q.z, q.w))
            arm = self.arm.snapshot()
            if not arm['telemetry']['fresh'] or arm['telemetry'].get('error'):
                raise ValueError('机械臂反馈已过期或存在故障')
            if self.arm.teach_active or self.arm.teach_pending or self.arm.busy or self.arm.hold_active:
                raise ValueError('机械臂正在操作，请停稳后重新取值')
            current = arm['telemetry']['joints']
            if max(abs(current[f'joint{i+1}']-v) for i, v in enumerate(joints)) > .002:
                raise ValueError('取值时机械臂姿态改变，请重新取值')
            matrices = arm['transforms']
            base_to_flange = np.linalg.inv(np.asarray(matrices['base_link'])) @ np.asarray(matrices['gripper_flange'])
            p = camera_point_to_base([xyz[k] for k in ('x', 'y', 'z')], base_to_flange, camera_to_optical)
            corrected, offset = self.correction.apply(p)
            return dict(ok=True, x=corrected[0], y=corrected[1], z=corrected[2],
                        raw_xyz={'x': p[0], 'y': p[1], 'z': p[2]},
                        offset_mm=offset, frame_id='base_link',
                        source_frame=source, calibration_id=CALIBRATION_ID,
                        transform_source='measured_joint_fk_and_camera_internal_tf')
        except Exception as exc:
            _exception_logger.warning('handeye_coordinates.CameraArmCoordinates.convert: exception handled (details omitted)')
            return dict(ok=False, frame_id='base_link', message=f'机械臂系坐标暂不可用：{exc}')
