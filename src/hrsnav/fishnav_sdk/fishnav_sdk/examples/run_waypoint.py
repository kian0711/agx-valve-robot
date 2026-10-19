#!/usr/bin/env python3
from __future__ import annotations

import sys

from common import client


WAYPOINT_ID = 101

# Set this to True only when the robot is in a safe place to start navigation.
CONFIRM_MOVE = False


def main() -> int:
    if not CONFIRM_MOVE:
        print("refusing to move robot: set CONFIRM_MOVE = True in this file", file=sys.stderr)
        return 1
    nav = client()
    print(nav.nav_goto_waypoint(WAYPOINT_ID))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
