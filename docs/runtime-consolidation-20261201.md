# Runtime dependency consolidation — 2026-12-01

The supported entry point is `/home/dog/agx_arm`, a symlink to the single active
checkout `/home/dog/agx_arm_accept_20261020`. The dated target is the same version,
not a second checkout. Do not rename the installed prefix without checking its
compiled and generated paths.

## Included dependencies

- `deploy/boot/accept-launch.sh`: guarded launcher previously kept in the archive.
- `deploy/hardware/`: the exact deployed CAN routing, preparation and recovery
  scripts from the retired workspace. They retain hardware identity checks.
- `deploy/web-login/`: deployed login gateway and its HTML page.
- `runtime-private/`: device credentials, boot state, runtime configuration and
  audit logs, excluded from Git. Migration preserves the original files and
  permissions; fresh credential templates cannot substitute for this directory.
- `deploy/consolidated/systemd/`: copies of the migrated live unit files and
  drop-ins. These supplement the existing deployment templates; preserve other
  installed drop-ins when installing them. They are not a complete replacement
  for all system configuration.

The supported services and login shell no longer reference `/home/dog/agx_arm_ws`
or `/home/dog/agx_arm_archive`. The installed colcon prefix-chain files had an
obsolete parent overlay removed; `/opt/ros/humble` and the shared `ros2_ws` overlay
remain. On a future rebuild, source ROS and the intended shared overlay in a
fresh shell, not a retired AGX workspace. The unused static panel-detector unit
was removed; its package was not present in the active installation.

ROS, system packages, shared chassis services, the existing camera-video helper,
and other machine-level services remain external dependencies; this migration
is not a self-contained OS image. Historical acceptance manifests and phase
records describe their original paths and must not be treated as current unit
configuration.

## Verification

- Bash/Python syntax checks for the changed deployment files passed.
- Current user unit validation passed. System unit validation emitted only
  unrelated existing NVIDIA/snapd unit warnings.
- Fresh ROS environment contains no retired workspace/archive path; hardware-
  blocked application imports passed.
- Three consecutive idle checks preceded the controlled service restart. No
  enable, homing, jogging or other robot movement command was sent.
- After the old directory paths were removed, four observations over at least
  60 seconds passed: fresh fault-free arm feedback and idle/gimbal boot gates,
  HTTP 200 from the login gateway, local web backend and public `/studio` entry,
  stable migrated service PIDs and no legacy paths in their environments.
- Deployment and default-path regression tests: 5 passed, with shared hardware
  isolation enabled. This does not claim a full test suite, reboot test or
  physical-motion acceptance test.

## Recovery and existing work

Migration evidence and private rollback material are under
`~/.local/share/agx-consolidation/20261201-222805/`. The retired directories are
kept as a verified compressed recovery archive, not active workspaces. Inspect
or restore into a separate directory first; never unpack over live files.
The old Git object database and its two preserved linked worktrees remain in
private recovery storage. Their uncommitted contents are retained.

The main checkout already had unrelated modified, deleted and untracked files.
Only consolidation-related paths are included in this change. Service-file
backups are compared before replacement to reject concurrent edits. Private
credentials, installation products, logs and recovery packages are not committed.
