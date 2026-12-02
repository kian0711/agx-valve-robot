#!/usr/bin/env python3
"""Single project registry and cross-host cooperative write lease."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

ROOT = Path('/home/dog/agx_arm')
STATE = ROOT / 'runtime-private/development'
LOCK = STATE / 'writer.lock'
META = STATE / 'writer.json'


def assert_lease():
    STATE.mkdir(parents=True, exist_ok=True)
    with LOCK.open('a+') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            info = json.loads(META.read_text())
            if info.get('token') and secrets.compare_digest(info['token'], os.environ.get('AGX_PROJECT_LEASE', '')):
                return
            raise RuntimeError('Another session owns the project write lease')
    raise RuntimeError('Use the project entry launcher to acquire a write lease first')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['status', 'lease', 'run', 'assert-lease'])
    p.add_argument('--owner', default='interactive')
    p.add_argument('--reason', default='project maintenance')
    p.add_argument('command', nargs=argparse.REMAINDER)
    args = p.parse_args()
    if args.action == 'assert-lease':
        assert_lease()
        return 0
    os.chdir(ROOT)
    subprocess.run(['python3', 'tools/check_workspace.py'], check=True, stdout=sys.stderr)
    if args.action == 'status':
        print((ROOT / 'PROJECT_ENTRY.md').read_text())
        return 0
    STATE.mkdir(parents=True, exist_ok=True)
    with LOCK.open('a+') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Project is being modified by another session; wait, do not remove the lock')
        token = secrets.token_hex(24)
        info = {'owner': args.owner, 'reason': args.reason, 'pid': os.getpid(), 'started_at': time.time(), 'token': token}
        META.write_text(json.dumps(info)); META.chmod(0o600)
        try:
            if args.action == 'lease':
                print(json.dumps({'token': token}), flush=True)
                # Holding this SSH input stream keeps the lease alive. EOF releases it.
                for _ in sys.stdin:
                    pass
                return 0
            command = args.command
            if command[:1] == ['--']:
                command = command[1:]
            if not command:
                raise RuntimeError('A foreground command is required; do not detach writers')
            env = dict(os.environ, AGX_PROJECT_LEASE=token)
            return subprocess.call(command, cwd=ROOT, env=env, pass_fds=(handle.fileno(),))
        finally:
            # Keep the lock inode; unlinking it could allow concurrent owners.
            META.write_text('{}')


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        print('Project entry: ' + str(error), file=sys.stderr)
        sys.exit(2)
