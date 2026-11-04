"""Startup-only policy. Import performs no I/O; callers retain one immutable result."""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.mode')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import argparse
from dataclasses import dataclass
import logging
import math
import os
from pathlib import Path
import stat
import threading
from urllib.parse import urlsplit

import yaml

_LOCAL_ORIGINS = ('http://127.0.0.1:8082', 'http://localhost:8082')
_LEVELS = ('debug', 'info', 'warning', 'error', 'fatal')


class ModeSpeedError(ValueError):
    """Explicit speed lacks or exceeds an approved repository ceiling."""


@dataclass(frozen=True)
class Mode:
    """Validated policy; speed None inherits the future production limit."""
    mode: str = 'production'
    bind_address: str = '127.0.0.1'
    allowed_origins: tuple = _LOCAL_ORIGINS
    log_level: str = 'info'
    diagnostics_api: bool = False
    speed_percent: float = None

    @property
    def authentication_required(self):
        return True

    def differences(self):
        """Return effective deviations for startup logging and future UI."""
        production = Mode()
        return {key: {'production': getattr(production, key), 'current': getattr(self, key)}
                for key in ('mode', 'bind_address', 'allowed_origins', 'log_level',
                            'diagnostics_api', 'speed_percent')
                if getattr(self, key) != getattr(production, key)}

    def diagnostics_status(self, authenticated):
        """Policy for future routes; no HTTP endpoint is installed here."""
        if not self.diagnostics_api:
            return 404
        return 200 if authenticated is True else 401

    def log_startup(self, logger):
        if self.mode == 'debug':
            logger.warning('AGX STUDIO RUNNING IN DEBUG MODE; differences=' +
                           repr(self.differences()))
        else:
            logger.info('mode=production')


class _UniqueLoader(yaml.SafeLoader):
    pass


def _unique_mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if key in result:
            raise ValueError('duplicate configuration key')
        result[key] = loader.construct_object(value_node)
    return result


_UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def _read_private_yaml(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'r', encoding='utf-8') as stream:
        metadata = os.fstat(stream.fileno())
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError('mode file must be regular')
        if stat.S_IMODE(metadata.st_mode) != 0o600 or metadata.st_uid != os.getuid():
            raise ValueError('mode file requires current user and permissions 0600')
        text = stream.read(65537)
        if len(text) > 65536:
            raise ValueError('mode file too large')
        return yaml.load(text, Loader=_UniqueLoader)


def _origin(value):
    if not isinstance(value, str):
        raise ValueError('origin must be a string')
    parsed = urlsplit(value)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname or
            parsed.username or parsed.password or parsed.path or parsed.query or
            parsed.fragment or '*' in value):
        raise ValueError('origins must be explicit HTTP(S) origins')
    _ = parsed.port
    return value


def _repository_limits_path():
    # Installed package data is the sole default; no parent/source-tree fallback.
    try:
        from agx_studio_common.speed_limits import installed_limits_path
        return installed_limits_path()
    except (ImportError, LookupError):
        return None


def _checked_speed(value, limits_path):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError('debug.speed_percent must be a finite positive number')
    if not math.isfinite(value) or value <= 0:
        raise ValueError('debug.speed_percent must be a finite positive number')
    try:
        path = Path(limits_path) if limits_path is not None else _repository_limits_path()
        if path is None:
            raise ValueError('repository limits unavailable')
        limits = yaml.safe_load(path.read_text(encoding='utf-8'))
        ceiling = limits['speed_percent_hard_max']
        if (isinstance(ceiling, bool) or not isinstance(ceiling, (int, float)) or
                not math.isfinite(ceiling) or ceiling <= 0):
            raise ValueError('invalid repository ceiling')
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as exc:
        raise ModeSpeedError('speed override requires approved repository limits') from exc
    if value > ceiling:
        raise ModeSpeedError('debug.speed_percent exceeds repository speed_percent_hard_max')
    return float(value)


def load_mode(path=None, *, environ=None, logger=None, limits_path=None):
    """Read once; invalid config fails closed, unsafe explicit speed aborts.

    Path injection is for tests/deployment, never mode.yaml or AGX_MODE.
    CLI exposes no path or ceiling override. Keep the result until restart.
    """
    logger = logger if logger is not None else logging.getLogger('valve_detector.mode')
    environ = os.environ if environ is None else environ
    path = Path(path) if path is not None else _paths.config_file('mode.yaml')
    try:
        data = _read_private_yaml(path)
        if not isinstance(data, dict) or data.get('mode') not in ('production', 'debug'):
            raise ValueError('mode must be production or debug')
        if set(data) - {'mode', 'debug'}:
            raise ValueError('unsupported mode setting')
        forced = environ.get('AGX_MODE')
        if forced not in (None, '', 'production', 'debug'):
            raise ValueError('invalid AGX_MODE')
        if data['mode'] == 'production' or forced == 'production':
            if 'debug' in data:
                logger.warning('production ignores debug settings')
            if forced == 'debug':
                logger.warning('AGX_MODE cannot elevate production to debug')
            result = Mode()
        else:
            debug = data.get('debug', {})
            if not isinstance(debug, dict):
                raise ValueError('debug must be a mapping')
            if set(debug) - {'bind_address', 'allowed_origins', 'log_level',
                             'diagnostics_api', 'speed_percent'}:
                raise ValueError('unsupported debug setting')
            bind = debug.get('bind_address', '127.0.0.1')
            if bind not in ('127.0.0.1', 'localhost', '::1', '0.0.0.0', '::'):
                raise ValueError('invalid debug bind_address')
            origins = debug.get('allowed_origins', list(_LOCAL_ORIGINS))
            if not isinstance(origins, list):
                raise ValueError('allowed_origins must be a list')
            origins = tuple(_origin(origin) for origin in origins)
            level = debug.get('log_level', 'debug')
            if level not in _LEVELS:
                raise ValueError('invalid log_level')
            diagnostics = debug.get('diagnostics_api', True)
            if type(diagnostics) is not bool:
                raise ValueError('diagnostics_api must be boolean')
            speed = _checked_speed(debug.get('speed_percent'), limits_path)
            result = Mode('debug', bind, origins, level, diagnostics, speed)
    except ModeSpeedError as exc:
        logger.error(str(exc))
        raise
    except (OSError, ValueError, TypeError, KeyError, RecursionError, yaml.YAMLError):
        # YAML exceptions may contain private values; never log their contents.
        logger.error('mode configuration missing, invalid or not private; using production')
        result = Mode()
    result.log_startup(logger)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description='Read AGX startup mode without configuration writes')
    parser.add_argument('command', choices=['get', 'speed-percent', 'log-level', 'site-get'])
    parser.add_argument('key', nargs='?')
    args = parser.parse_args(argv)
    if args.command == 'site-get':
        from agx_studio_common.site_config import site_value
        try:
            print(site_value(args.key))
            return 0
        except (ValueError, OSError, KeyError):
            return 2
    logging.basicConfig(level=logging.INFO)
    try:
        mode = load_mode()
        if args.command == 'speed-percent':
            from agx_studio_common.speed_limits import driver_speed
            print(format(driver_speed(), 'g'))
            return 0
    except (ModeSpeedError, ValueError):
        return 2
    print(mode.log_level if args.command == 'log-level' else mode.mode)
    return 0


_ROS_MODE = None
_ROS_MODE_LOCK = threading.Lock()


def load_ros_mode(logger, *, strict=False):
    """Read a process logging snapshot; only explicit strict callers may abort.

    Strict validation never reuses a non-strict production fallback. Actual
    speed consumers must validate limits explicitly when applying a speed.
    """
    global _ROS_MODE
    try:
        from rclpy.logging import LoggingSeverity
        with _ROS_MODE_LOCK:
            if strict:
                result = load_mode(logger=logger)
            else:
                if _ROS_MODE is None:
                    _ROS_MODE = load_mode(logger=logger)
                else:
                    _ROS_MODE.log_startup(logger)
                result = _ROS_MODE
        severity = 'WARN' if result.log_level == 'warning' else result.log_level.upper()
        logger.set_level(getattr(LoggingSeverity, severity))
        from agx_studio_common.logging_bridge import configure_module_logging
        configure_module_logging(result, logger)
        return result
    except Exception:
        _exception_logger.warning('mode.load_ros_mode: exception handled (details omitted)')
        if strict:
            raise
        with _ROS_MODE_LOCK:
            _ROS_MODE = Mode()
        try:
            logger.set_level(20)  # ROS INFO, even if the logging enum import failed.
        except Exception:
            _exception_logger.warning('mode.load_ros_mode: exception handled (details omitted)')
            pass
        try:
            logger.error('mode startup failed; using mode=production log_level=info')
        except Exception:
            # A broken logging backend must not prevent a safety node from starting.
            _exception_logger.warning('mode.load_ros_mode: exception handled (details omitted)')
            pass
        try:
            from agx_studio_common.logging_bridge import configure_module_logging
            configure_module_logging(_ROS_MODE, logger)
        except Exception:
            _safety_logger.error("mode.load_ros_mode: fallback logging configuration failed")
        return _ROS_MODE
