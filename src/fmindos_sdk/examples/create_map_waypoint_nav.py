#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
import time
from typing import Any

from nav_sdk import NavClient


# Change these values for your robot and account.
BASE_URL = "http://127.0.0.1:8888/api/nav"
USERNAME = "admin"
PASSWORD = __import__('os').environ.get('AGX_PASSWORD', '')

MAP_NAME = f"sdk-demo-{int(time.time())}"
WAYPOINT_NAME = "sdk-demo-waypoint"

# Set this to True only when the robot is in a safe place to start navigation.
CONFIRM_MOVE = False


def show(step: str, data: Any) -> None:
    print(f"\n== {step} ==")
    print(json.dumps(data, ensure_ascii=False, indent=2))


def find_id(data: Any, *names: str) -> int | None:
    if isinstance(data, dict):
        for name in names:
            value = data.get(name)
            if isinstance(value, int):
                return value
            if isinstance(value, str) and value.isdigit():
                return int(value)
        for value in data.values():
            found = find_id(value, *names)
            if found is not None:
                return found
    elif isinstance(data, list):
        for item in data:
            found = find_id(item, *names)
            if found is not None:
                return found
    return None


def create_waypoint(nav: Any, map_id: int, waypoint_name: str) -> Any:
    return nav.waypoint_current_position(map_id, name=waypoint_name)

    # If you want to create a waypoint from known coordinates instead, use:
    # return nav.waypoint_create(map_id, name=waypoint_name, x=1.0, y=2.0, yaw=0.0)


def main() -> int:
    if not CONFIRM_MOVE:
        print("refusing to move robot: set CONFIRM_MOVE = True in this file", file=sys.stderr)
        return 1

    nav = NavClient(BASE_URL)
    nav.login(USERNAME, PASSWORD)

    created_map = nav.maps_create(MAP_NAME)
    show("create map", created_map)
    map_id = find_id(created_map, "map_id", "id")
    if map_id is None:
        print("could not find map_id in create-map response", file=sys.stderr)
        return 1

    created_waypoint = create_waypoint(nav, map_id, WAYPOINT_NAME)
    show("create waypoint", created_waypoint)
    waypoint_id = find_id(created_waypoint, "waypoint_id", "id")
    if waypoint_id is None:
        print("could not find waypoint_id in create-waypoint response", file=sys.stderr)
        return 1

    finished_map = nav.maps_create_finish(map_id)
    show("finish mapping", finished_map)

    started_nav = nav.nav_start(map_id, waypoint_ids=[waypoint_id])
    show("start navigation", started_nav)

    goto_result = nav.nav_goto_waypoint(waypoint_id)
    show("goto waypoint", goto_result)

    print(f"\nmap_id={map_id} waypoint_id={waypoint_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
