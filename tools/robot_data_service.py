"""Run a navigation or spatial gateway without loading the camera SDK."""
import argparse
import json
import sys
from pathlib import Path

from aiohttp import web
from robot_gateway import install


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--role", required=True, choices=("navigation", "spatial"))
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    config["gateway_role"] = args.role
    port = config[args.role + "_port"]
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Invalid local service port")
    application = web.Application()
    gateway = install(application, config, None)
    if args.role == "spatial" and config.get("sdk_path"):
        sys.path.insert(0, config["sdk_path"])
        from nav_sdk import NavClient
        gateway.pose_client = NavClient
    web.run_app(application, host="127.0.0.1", port=port, access_log=None,
                handler_cancellation=True)


if __name__ == "__main__":
    main()
