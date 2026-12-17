"""Read installed limits only; no configuration writes or hardware imports."""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.speed_limits')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
from dataclasses import dataclass
import math
from pathlib import Path

import yaml


@dataclass(frozen=True)
class SpeedLimits:
    production: float
    hard_max: float
    linear: float
    angular: float
    joint: float
    playback: float


def installed_limits_path():
    from ament_index_python.packages import get_package_share_directory
    return Path(get_package_share_directory('agx_studio_common')) / 'config/limits.yaml'


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError('speed must be a finite positive number')
    try:
        result = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError('speed must be a finite positive number') from exc
    if not math.isfinite(result) or result <= 0:
        raise ValueError('speed must be a finite positive number')
    return result


def load_limits(path=None):
    try:
        from agx_studio_common.mode import _UniqueLoader
        data = yaml.load((Path(path) if path is not None else installed_limits_path())
                         .read_text(encoding='utf-8'), Loader=_UniqueLoader)
        web = data['web']
        result = SpeedLimits(number(data['production']['speed_percent']),
                             number(data['speed_percent_hard_max']),
                             *(number(web[key]) for key in
                               ('linear_mm_s', 'angular_deg_s', 'joint_deg_s', 'playback_deg_s')))
        if result.production > result.hard_max or result.hard_max > 100:
            raise ValueError('invalid driver percentage')
        return result
    except Exception as exc:
        _safety_logger.error('speed_limits.load_limits: exception handled (details omitted)')
        raise ValueError('installed speed limits missing or invalid') from exc


def driver_speed(*, mode_path=None, limits_path=None, environ=None):
    from agx_studio_common.mode import load_mode, ModeSpeedError
    limits = load_limits(limits_path)
    # Logging readers may fail back to production; an explicit invalid speed
    # must still abort at the consumer, before launching a driver.
    import os
    from agx_studio_common.mode import _read_private_yaml
    path = Path(mode_path) if mode_path is not None else _paths.config_file('mode.yaml')
    try:
        raw = _read_private_yaml(path)
    except Exception:
        _exception_logger.warning('speed_limits.driver_speed: exception handled (details omitted)')
        raw = {}
    env = os.environ if environ is None else environ
    if isinstance(raw, dict) and raw.get('mode') == 'debug' and env.get('AGX_MODE') != 'production':
        debug = raw.get('debug', {})
        if isinstance(debug, dict) and 'speed_percent' in debug:
            try:
                explicit = number(debug['speed_percent'])
                if explicit > limits.hard_max:
                    raise ValueError('above hard maximum')
            except ValueError as exc:
                raise ModeSpeedError('debug speed invalid or exceeds approved maximum') from exc
    mode = load_mode(mode_path, limits_path=limits_path, environ=environ)
    speed = limits.production if mode.speed_percent is None else mode.speed_percent
    if speed > limits.hard_max:
        raise ModeSpeedError('driver speed exceeds approved hard maximum')
    return speed


def web_speed(value, kind):
    limits = load_limits()
    ceiling = getattr(limits, kind)
    if isinstance(value, bool):
        raise ValueError('invalid Web speed')
    try:
        speed = number(float(value))
    except (TypeError, OverflowError) as exc:
        raise ValueError('invalid Web speed') from exc
    if speed > ceiling:
        raise ValueError(f'Web {kind} speed exceeds {ceiling:g}')
    return speed


def requested_speed(value):
    """Validate an operator setpoint without an arbitrary Web speed cap."""
    if isinstance(value, bool):
        raise ValueError('invalid Web speed')
    try:
        return number(float(value))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('invalid Web speed') from exc


def validate_web_command(data):
    # Stop and cancellation must never depend on a limits file or stale speed fields.
    if data.get('cmd') not in {'jog_start', 'joint_start', 'jog_heartbeat',
                               'preview', 'joint_preview', 'xyz_move', 'xyz_preview',
                               'saved_pose_move', 'workflow_plan'}:
        return
    load_limits()  # Missing installed policy rejects motion, never stop.
    if data['cmd'] in {'jog_start', 'joint_start', 'jog_heartbeat', 'saved_pose_move'}:
        # Held-button jogs and saved-pose actions use the operator speed setpoint.
        # Servo/planning still apply robot-model and collision safeguards.
        if 'speed_mm_s' in data:
            requested_speed(data['speed_mm_s'])
        if 'speed_deg_s' in data:
            requested_speed(data['speed_deg_s'])
        return
    if 'speed_mm_s' in data:
        web_speed(data['speed_mm_s'], 'linear')
    if 'speed_deg_s' in data:
        # G11 spin is a confirmed preset with a joint-rate setpoint, not a
        # free Cartesian angular command. Its linear limit still applies.
        if (data['cmd'] == 'xyz_move' and data.get('client') == 'dog_ops_recovery'
                and data.get('coordinate_mode') == 'shortcut'
                and data.get('shortcut') == 'relative_gripper_local_z_minus90'):
            requested_speed(data['speed_deg_s'])
            return
        kind = ('playback' if data['cmd'] == 'saved_pose_move' else
                'joint' if data['cmd'].startswith('joint') else 'angular')
        web_speed(data['speed_deg_s'], kind)
