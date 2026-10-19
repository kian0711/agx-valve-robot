#!/usr/bin/env python3

import argparse
import base64
import binascii
import json
import os
import signal
import sys

try:
    import websocket
except Exception as exc:
    print(
        "Failed to import websocket-client. Install it with: pip3 install websocket-client",
        file=sys.stderr,
    )
    raise SystemExit(1) from exc


DEFAULT_URL = (
    os.environ.get("WEBSOCKET_URL")
    or os.environ.get("WS_URL")
    or "ws://127.0.0.1:9090"
)

RUNNING = True


def stop(_signum, _frame) -> None:
    global RUNNING
    RUNNING = False


def summarize_binary_field(value: str) -> str | None:
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return None

    preview = ", ".join(str(byte) for byte in raw[:16])
    if len(raw) > 16:
        preview += ", ..."
    return f"<{len(raw)} bytes: [{preview}]>"


def format_scalar(value, key: str | None = None) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        if key == "data":
            summary = summarize_binary_field(value)
            if summary is not None:
                return summary
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def format_message(value, indent: int = 0) -> list[str]:
    prefix = " " * indent

    if isinstance(value, dict):
        lines: list[str] = []
        for key, item in value.items():
            if isinstance(item, (dict, list)):
                lines.append(f"{prefix}{key}:")
                lines.extend(format_message(item, indent + 2))
            else:
                lines.append(f"{prefix}{key}: {format_scalar(item, key)}")
        return lines or [f"{prefix}{{}}"]

    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, (dict, list)):
                child_lines = format_message(item, indent + 2)
                first_line = child_lines[0].lstrip()
                lines.append(f"{prefix}- {first_line}")
                lines.extend(child_lines[1:])
            else:
                lines.append(f"{prefix}- {format_scalar(item)}")
        return lines or [f"{prefix}[]"]

    return [f"{prefix}{format_scalar(value)}"]


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Subscribe to a topic over websocket and print messages."
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="websocket URL")
    parser.add_argument("--topic", default="/livox/lidar", help="topic name")
    parser.add_argument(
        "--topic-type",
        default="sensor_msgs/msg/PointCloud2",
        help="ROS message type for subscribe",
    )
    return parser


def main() -> int:
    args = build_arg_parser().parse_args()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    ws = websocket.create_connection(args.url)
    try:
        ws.send(
            json.dumps(
                {
                    "op": "subscribe",
                    "topic": args.topic,
                    "type": args.topic_type,
                    "queue_length": 1,
                }
            )
        )

        print(f"Subscribed: {args.url} {args.topic} ({args.topic_type})")

        while RUNNING:
            payload = json.loads(ws.recv())
            if payload.get("op") != "publish" or payload.get("topic") != args.topic:
                continue

            for line in format_message(payload.get("msg", {})):
                print(line)
            print("---")
    finally:
        try:
            ws.send(json.dumps({"op": "unsubscribe", "topic": args.topic}))
        except Exception:
            pass
        ws.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

