"""Explicit manual bootstrap only; no deployment, services or hardware actions."""
import argparse
import os
from pathlib import Path
import secrets
import sys


def create_token(path=None):
    path = Path(path) if path is not None else Path.home()/'.config/agx-studio/web-token'
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, 'w', encoding='ascii') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(secrets.token_urlsafe(32) + '\n')
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description='Manually initialize a private Web token; never overwrite')
    parser.add_argument('--create', action='store_true', required=True)
    parser.parse_args(argv)
    try:
        created = create_token()
    except (OSError, ValueError):
        print('Token initialization failed; check directory permissions', file=sys.stderr)
        return 1
    print('Web token created with permissions 0600' if created else 'Web token exists; left unchanged')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
