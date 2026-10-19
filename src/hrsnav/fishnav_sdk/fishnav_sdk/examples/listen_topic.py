#!/usr/bin/env python3
from __future__ import annotations

import json

from common import client


TOPIC = "/bms_soc"
MESSAGE_TYPE = "std_msgs/msg/Float32"
COUNT = 3


def main() -> None:
    nav = client()

    message = nav.get_topic_message(TOPIC, MESSAGE_TYPE, timeout=5)
    print(json.dumps(message, ensure_ascii=False, indent=2))

    for message in nav.subscribe_topic(TOPIC, MESSAGE_TYPE, count=COUNT, timeout=10):
        print(json.dumps(message, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
