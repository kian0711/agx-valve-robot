"""One chassis credential reader: systemd credentials, or private external JSON.

No source files are changed or migrated here. An advertised credential directory
is authoritative: errors never silently fall back to another credential source.
"""
from agx_studio_common import paths as _paths
import json
import os
from pathlib import Path
import stat


class CredentialError(ValueError):
    """Sanitized credential validation failure."""


def _read(path, *, systemd=False):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'r', encoding='utf-8') as stream:
        meta = os.fstat(stream.fileno())
        permitted = (0o400, 0o600) if systemd else (0o600,)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or
                stat.S_IMODE(meta.st_mode) not in permitted):
            raise CredentialError('credential owner or permissions invalid')
        raw = stream.read(16385)
        if len(raw) > 16384:
            raise CredentialError('credential format invalid')
        return json.loads(raw)


def read_chassis_credentials(fallback_path=None, *, environ=None):
    environ = os.environ if environ is None else environ
    directory = environ.get('CREDENTIALS_DIRECTORY')
    try:
        if directory is not None:
            if not directory or not Path(directory).is_absolute():
                raise CredentialError('credential directory invalid')
            data = _read(Path(directory) / 'agx-chassis', systemd=True)
        else:
            path = Path(fallback_path) if fallback_path is not None else _paths.config_file('boot-home.json')
            # Credentials may never come from a tracked worktree.
            if any((parent/'.git').exists() for parent in path.resolve().parents):
                raise CredentialError('credential source must be outside repository')
            data = _read(path)
        if not isinstance(data, dict) or not all(
                isinstance(data.get(k), str) and data[k] for k in ('username', 'password')):
            raise CredentialError('credential fields missing or invalid')
        return {'username': data['username'], 'password': data['password']}
    except (OSError, ValueError, TypeError, UnicodeError):
        raise CredentialError('chassis credentials unavailable or invalid') from None
