#!/usr/bin/env python3
"""CAN startup is independent of chassis networking; runtime owns guarded homing.

ExecStartPre prepares CAN. No login, enable, or motion is performed here.
"""
import json
from pathlib import Path

CONFIG = Path('/home/dog/.config/agx-studio/boot-home.json')


def main():
    config = json.loads(CONFIG.read_text())
    if not config.get('enabled'):
        return
    print('COLD_BOOT_STAGE can_ready; alignment deferred to guarded runtime recovery; '
          'no chassis login or arm motion during service startup', flush=True)


if __name__ == '__main__':
    main()
