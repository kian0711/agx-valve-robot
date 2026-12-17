# Startup latency

The optional legacy motor service `hm-can1.service` prepares verified PCAN
`can2`; the Nero arm uses `can0`. After hardware routing finishes, skip the
legacy unit when `/sys/class/net/can2` does not exist. Do not add a required
`can2.device` job: an absent adapter otherwise holds the boot transaction for
90 seconds. The hardware identity checks in `can2_prepare.py` remain active.

`startup_values.py` reads the validated mode, site and driver speed in one
process per launcher. Driver limits and production fallback policy are retained;
invalid site or driver speed fails without printing partial launcher values.
Do not source `env.sh` during tests: test the read-only helper and use `bash -n`.

G11 OSD, network settings and gripper control wait for their configured local
address before binding. The check exits immediately when ready, polls at 100 ms,
and fails after 30 seconds so systemd can retry. It sends no robot commands.

Installation: from the canonical project lease, authenticate sudo and run
`python3 tools/install_startup_optimizations.py --apply`. This only installs unit
configuration and reloads systemd metadata; it does not restart services.

Verification must distinguish OS target completion from actual arm readiness.
Record systemd monotonic boot times, boot-home readiness, gripper readiness,
G11 feedback and camera frames. Keep fault checks, collision/limit checks,
calibration and homing speed unchanged. Reboot verification requires a clear
motion envelope and an onsite observer because the existing boot routine moves
the arm. Private measurements and initial failed test logs remain under
`runtime-private/boot-startup-speed/`; do not publish them as configuration.

## ROS and MoveIt startup

The generated workspace setup already sources the Humble underlay. Load it
separately only if colcon omitted that chain. The planning launcher executes
the same installed planning_boot entry point directly. It still requires fresh
joint feedback and the full stationary interval before launching MoveIt.

The measured launch expands the robot model once for its included launch
files. Each consumer gets independent parameters. The cache is local to the
launch context and keyed by model arguments, TCP offset and measured file
path and contents. No measurements persist in the cache across launches.
Run tools/test_boot_moveit_config.py with the installed Humble workspace
environment. It constructs parameters offline without starting ROS nodes.

For cold boot comparisons use journalctl -o short-monotonic. Time the initial
CAN alignment separately from planning readiness, both trajectory completions
and the final jog-ready check. Wall time can jump during network clock sync.
