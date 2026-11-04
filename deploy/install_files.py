"""Manual file installation only; no subprocesses or automatic service actions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import time


def install(workspace, user_units, config):
    source = Path(__file__).resolve().parent
    workspace = Path(workspace).resolve()
    user_units, config = Path(user_units).expanduser(), Path(config).expanduser()
    prefix = workspace / 'install'
    required = ['setup.bash', 'hm_motor_control/lib/hm_motor_control/hm_motor_node',
                'valve_detector/lib/valve_detector/agx-mode',
                'valve_detector/lib/valve_detector/agx-oneshot',
                'agx_studio_common/share/agx_studio_common/config/limits.yaml',
                'agx_studio_common/share/agx_studio_common/config/site.yaml',
                'valve_perception/share/valve_perception/config/handeye_eye_in_hand.yaml',
                'hm_motor_control/share/hm_motor_control/config/site.yaml']
    required += [name + '/share/ament_index/resource_index/packages/' + name
                 for name in ['agx_arm_bridge', 'agx_chassis_bridge', 'agx_studio_common', 'agx_studio_web', 'agx_task_workflow', 'valve_perception']]
    if not all((prefix / path).is_file() for path in required):
        raise ValueError('Build and review the candidate install prefix first; no files copied')
    if config.is_symlink():
        raise ValueError('config directory must not be a symlink')
    if config.exists() and (config.stat().st_uid != os.getuid() or
                            stat.S_IMODE(config.stat().st_mode) != 0o700):
        raise ValueError('config directory requires current owner and 0700')
    for name in ('mode.yaml', 'web-token'):
        existing = config / name
        if existing.is_symlink():
            raise ValueError('private configuration must not be a symlink')
        if existing.exists():
            metadata = existing.stat()
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid()
                    or stat.S_IMODE(metadata.st_mode) != 0o600):
                raise ValueError('existing private configuration requires owner and 0600')
    stamp = time.strftime('%Y%m%d-%H%M%S') + '-' + str(time.time_ns())
    archive = workspace / 'deployment-archive' / stamp
    operations = []
    for folder in ('boot', 'config', 'systemd/user'):
        for src in sorted((source / folder).rglob('*')):
            if not src.is_file():
                continue
            relative = src.relative_to(source)
            target = (user_units / src.relative_to(source / 'systemd/user')
                      if folder == 'systemd/user' else workspace / 'deploy' / relative)
            if target.resolve() == src.resolve():
                continue
            payload = src.read_bytes()
            if folder == 'systemd/user':
                payload = payload.replace(b'/home/dog/agx_arm_ws', str(workspace).encode())
            operations.append((target, relative, payload, stat.S_IMODE(src.stat().st_mode)))
    archive.mkdir(parents=True, exist_ok=False)
    manifest = []
    for target, relative, payload, permissions in operations:
        if target.is_symlink():
            raise ValueError('refusing symlink destination')
        if target.exists():
            backup = archive / relative
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
            manifest.append({'original': str(target), 'backup': str(backup),
                             'sha256': hashlib.sha256(backup.read_bytes()).hexdigest()})
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        target.chmod(permissions)
    (archive / 'MANIFEST.json').write_text(json.dumps(manifest, indent=2) + '\n')
    config.mkdir(parents=True, exist_ok=True, mode=0o700)
    mode = config / 'mode.yaml'
    try:
        fd = os.open(mode, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        pass  # Never overwrite an existing operating mode.
    else:
        with os.fdopen(fd, 'w') as stream:
            stream.write('mode: production\n')
    from init_web_token import create_token
    # Token creation is deliberately separate: preserve existing credentials.
    if not (config / 'web-token').exists():
        create_token(config / 'web-token')
    print('Files installed; backups: ' + str(archive / 'MANIFEST.json'))
    print('Manual next step: systemctl --user daemon-reload')
    print('After operator safety checks, manually restart each approved service.')
    print('Example only: systemctl --user restart agx-studio.target hm-motor.service')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true', required=True)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--user-units', type=Path, default=Path.home() / '.config/systemd/user')
    parser.add_argument('--config', type=Path, default=Path(os.environ.get('AGX_STUDIO_CONFIG_DIR', str(Path.home() / '.config/agx-studio'))))
    args = parser.parse_args()
    install(args.workspace, args.user_units, args.config)


if __name__ == '__main__':
    main()
