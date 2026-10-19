#!/usr/bin/env python3
"""Read-only Jetson-to-chassis check using the installed hrsnav NavClient."""

from __future__ import annotations

import getpass
import json
import socket
import sys
from pathlib import Path


HOST = "192.168.123.100"
PORT = 8888
BASE_URL = f"http://{HOST}:{PORT}/api/nav"
SDK_PATH = Path(__file__).resolve().parent.parent / "hrsnav" / "fishnav_sdk" / "fishnav_sdk"


def main() -> int:
    try:
        with socket.create_connection((HOST, PORT), timeout=3):
            pass
    except OSError as exc:
        print(f"TCP {HOST}:{PORT} 未连通：{exc}", file=sys.stderr)
        return 2

    sys.path.insert(0, str(SDK_PATH))
    from nav_sdk import NavClient

    nav = NavClient(BASE_URL, timeout=6)
    password = getpass.getpass("底盘 navsys 密码：")
    try:
        nav.login("navsys", password)
        result = {
            "estop": nav.nav_estop_state(),
            "nav": nav.nav_state(),
            "current_task": nav.tasks_current_run(),
            "maps": nav.maps_list(summary=True),
        }
    except Exception as exc:
        print(f"接口检查失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
