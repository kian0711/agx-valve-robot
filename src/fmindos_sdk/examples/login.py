#!/usr/bin/env python3
from __future__ import annotations

from common import client


def main() -> None:
    print(client().user_info())


if __name__ == "__main__":
    main()
