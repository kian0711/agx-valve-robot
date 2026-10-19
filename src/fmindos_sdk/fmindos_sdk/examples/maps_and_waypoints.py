#!/usr/bin/env python3
from __future__ import annotations

import json

from common import client


MAP_ID: int | None = None


def main() -> None:
    nav = client()
    maps = nav.maps_list(summary=True)
    print(json.dumps(maps, ensure_ascii=False, indent=2))

    if MAP_ID is None:
        return

    data = {
        "map": nav.maps_get(MAP_ID),
        "waypoints": nav.waypoints(MAP_ID, summary=True),
        "dock_waypoint": nav.dock_waypoint(MAP_ID),
        "recorded_routes": nav.recorded_routes(MAP_ID),
        "forbidden_zones": nav.forbidden_zones(MAP_ID),
        "slow_zones": nav.slow_zones(MAP_ID),
        "stop_zones": nav.stop_zones(MAP_ID),
    }
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
