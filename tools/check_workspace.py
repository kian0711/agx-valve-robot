#!/usr/bin/env python3
"""Read-only guard for the sole maintained Jetson AGX checkout."""
from pathlib import Path
import subprocess
import sys

ENTRY = Path('/home/dog/agx_arm')
EXPECTED = Path('/home/dog/agx_arm_accept_20261020')


def check():
    root = ENTRY.resolve(strict=True)
    if root != EXPECTED.resolve(strict=True):
        raise RuntimeError('The canonical AGX entry points to an unapproved checkout')
    if not Path.cwd().resolve().is_relative_to(root):
        raise RuntimeError('Run this operation inside /home/dog/agx_arm only')
    if Path(__file__).resolve().parents[1] != root:
        raise RuntimeError('Do not use a copied checker or a historical checkout')
    top = subprocess.check_output(
        ['git', 'rev-parse', '--show-toplevel'], text=True, stderr=subprocess.DEVNULL).strip()
    if Path(top).resolve() != root:
        raise RuntimeError('A nested or alternate Git checkout is not the maintained workspace')
    for name in ('agx_arm_ws', 'agx_arm_archive', 'agx_arm_中间版本'):
        path = ENTRY.parent / name
        if path.exists() or path.is_symlink():
            raise RuntimeError('Retired directory reappeared: ' + str(path))
    print('AGX workspace verified: /home/dog/agx_arm')


if __name__ == '__main__':
    try:
        check()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print('AGX workspace check failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
