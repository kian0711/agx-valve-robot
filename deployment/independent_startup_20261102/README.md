# Independent startup, retained motion interlocks

The arm remains mounted on the chassis. This change separates service startup and login, not physical motion safety.

- `boot_alignment.py` is deployed to `/home/dog/nero_autostart/boot_alignment.py`. CAN setup remains in the existing systemd ExecStartPre. Cold boot no longer waits 120 seconds for chassis login or enables/moves the arm. Existing guarded runtime recovery owns subsequent alignment and homing.
- `boot_home.py` is deployed to both the source and installed `agx_task_workflow` package under `/home/dog/agx_arm_accept_20261020`. An offline chassis produces an explicit waiting state without implicit login. Available estop and stationary chassis remain required before automatic homing.
- Navigation, arm faults, joint limits, verified stow, emergency stop, and combined-task interlocks are unchanged.

Baseline: live boot_alignment SHA256 ce770256a71195b217ad377ec7f2154980f4a1454d2ff552be1066bd9329b9e2. Live installed boot_home SHA256 c078002efac9fe75b99221d518bf805e5f799c4c15c2c6e7c1f2e607578ef68b was newer than source; its limit-preparation implementation is preserved and reconciled into source. No credentials/configuration secrets are included.

Validation: `python3 test_independent_startup.py` uses isolated mocks, no robot SDK or network commands. Five tests cover startup with enabled/disabled configuration, offline chassis without login or recovery, unsafe chassis, safe admission, and bad arm feedback. This is software verification, not motion acceptance.

Deployment must back up both original source and installed files before copying. Do not restart the web service or homing service as part of file deployment: startup can resume automatic recovery when safety conditions permit. Existing running Python keeps its loaded implementation until a later safe service restart. Cold-boot changes apply at the next boot. Do not mark the boot gate ready or reset faults to make this change appear active.
