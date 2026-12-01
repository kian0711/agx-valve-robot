"""Startup path policy; helpers perform no filesystem writes."""
import os
from pathlib import Path


def _directory(key, default):
    path = Path(os.environ.get(key, str(default))).expanduser()
    if not path.is_absolute():
        raise ValueError(f'{key} must be an absolute path')
    return path


def config_dir():
    return _directory('AGX_STUDIO_CONFIG_DIR', Path.home() / '.config/agx-studio')


def workspace():
    return _directory('AGX_WS', Path.home() / 'agx_arm')


def log_dir():
    return _directory('AGX_LOG_DIR', Path.home() / 'logs')


def config_file(name):
    return config_dir() / name


def workspace_path(name):
    return workspace() / name


def log_path(name):
    return log_dir() / name


def autostart_path(name):
    if name == 'initial_position.json':
        return workspace_path('runtime-private/config') / name
    return workspace_path('deploy/nero-startup') / name


def record_log(name):
    # Preserve legacy records/ defaults; an explicit log override collects all logs.
    return log_dir() / name if 'AGX_LOG_DIR' in os.environ else workspace_path('records') / name
