#!/usr/bin/env python3
from __future__ import annotations

import json

from common import client


TOPIC = "/bms_soc"
MESSAGE_TYPE = "std_msgs/msg/Float32"
COUNT = 10


def main() -> None:
    nav = client()

    for msg in nav.topic_messages(TOPIC, MESSAGE_TYPE, count=COUNT, timeout=30):
        print(json.dumps(msg, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
