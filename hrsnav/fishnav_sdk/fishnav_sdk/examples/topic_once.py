#!/usr/bin/env python3
from __future__ import annotations

import json

from common import client


TOPIC = "/bms_soc"
MESSAGE_TYPE = "std_msgs/msg/Float32"


def main() -> None:
    nav = client()
    msg = nav.get_topic_message(TOPIC, MESSAGE_TYPE, timeout=5)
    print(json.dumps(msg, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
