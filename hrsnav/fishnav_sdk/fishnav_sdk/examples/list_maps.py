#!/usr/bin/env python3
from __future__ import annotations

import json

from common import client


def main() -> None:
    nav = client()
    print(json.dumps(nav.maps_list(summary=True), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
