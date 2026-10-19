#!/usr/bin/env python3
from __future__ import annotations

import json
from typing import Any, Callable

from common import client
from nav_sdk import ApiError, TransportError


def read(call: Callable[[], Any]) -> dict[str, Any]:
    try:
        return {"ok": True, "data": call()}
    except ApiError as exc:
        return {"ok": False, "status": exc.status, "error": str(exc)}
    except TransportError as exc:
        return {"ok": False, "error": str(exc)}


def main() -> None:
    nav = client()
    data = {
        "user": read(nav.user_info),
        "nav": read(nav.nav_state),
        "pose": read(nav.status_current_pose),
        "nav_serial": read(nav.status_nav_serial),
        "status": read(nav.status),
        "health": read(nav.status_health),
        "battery_low_threshold": read(nav.battery_low_threshold),
    }
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
