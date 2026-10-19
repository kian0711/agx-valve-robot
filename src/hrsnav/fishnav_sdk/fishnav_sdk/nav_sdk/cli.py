from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
import tempfile
from typing import Any

from .client import ApiError, NavClient, TransportError
from .endpoints import ENDPOINTS
from .network_bridge import NetworkBridgeConfig
from .webrtc import GimbalWebRTCClient, UsbCameraWebRTCClient, driver_host


class ExitCode:
    def __init__(self, code: int):
        self.code = code


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    client = NavClient(
        base_url=args.url,
        timeout=args.timeout,
        verify_tls=not args.insecure,
    )

    try:
        if args.cmd != "login" and args.username and args.password:
            client.login(args.username, args.password)
        result = _dispatch(client, args)
    except (ApiError, TransportError, RuntimeError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if isinstance(result, ExitCode):
        return result.code
    if result is None:
        return 0
    if isinstance(result, bytes):
        sys.stdout.buffer.write(result)
        return 0
    _print_json(result)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="navsdk",
        description="CLI for the FISHNAV navigation controller. Defaults: NAV_URL and NAV_TIMEOUT.",
    )
    parser.add_argument("--url", default=os.environ.get("NAV_URL", "http://127.0.0.1:8888/api/nav"))
    parser.add_argument("-u", "--username", default=os.environ.get("NAV_USERNAME"))
    parser.add_argument("-p", "--password", default=os.environ.get("NAV_PASSWORD"))
    parser.add_argument("--timeout", type=float, default=float(os.environ.get("NAV_TIMEOUT", "30")))
    parser.add_argument("--insecure", action="store_true", help="disable TLS certificate verification")

    sub = parser.add_subparsers(dest="cmd", required=True)

    login = sub.add_parser("login", help="login and print the server response")
    login.add_argument("username")
    login.add_argument("password")

    register_limited = sub.add_parser("register-limited", help="create a limited user after logging in as admin/navsys")
    register_limited.add_argument("username")
    register_limited.add_argument("password")

    call = sub.add_parser("call", help="make an arbitrary API call")
    call.add_argument("method", choices=["GET", "POST", "PUT", "DELETE", "PATCH", "get", "post", "put", "delete", "patch"])
    call.add_argument("path", help="API path, for example /maps/list")
    call.add_argument("-d", "--data", help="JSON body. Use '-' to read stdin")
    call.add_argument("-q", "--query", action="append", default=[], metavar="K=V", help="query parameter")
    call.add_argument("-H", "--header", action="append", default=[], metavar="K=V", help="extra header")
    call.add_argument("--raw", action="store_true", help="write raw response bytes")

    for method in ("get", "post", "put", "delete"):
        p = sub.add_parser(method, help=f"{method.upper()} an API path")
        p.add_argument("path")
        p.add_argument("-d", "--data", help="JSON body. Use '-' to read stdin")
        p.add_argument("-q", "--query", action="append", default=[], metavar="K=V")
        p.add_argument("-H", "--header", action="append", default=[], metavar="K=V")
        p.add_argument("--raw", action="store_true")

    download = sub.add_parser("download", help="download bytes from a GET endpoint")
    download.add_argument("path")
    download.add_argument("target")
    download.add_argument("-q", "--query", action="append", default=[], metavar="K=V")

    upload = sub.add_parser("upload", help="upload a file with multipart/form-data")
    upload.add_argument("path")
    upload.add_argument("file")
    upload.add_argument("--field", default="file", help="multipart field name")
    upload.add_argument("-d", "--data", help="JSON object of additional multipart fields")

    sse = sub.add_parser("sse", help="POST to an SSE endpoint and print each data event as one line")
    sse.add_argument("path")
    sse.add_argument("-d", "--data", help="JSON body. Use '-' to read stdin")

    ws = sub.add_parser("ws-url", help="print a WebSocket URL with token query parameter")
    ws.add_argument("name", help="events, audio, cmd-joy, or ws/<name>")

    topic = sub.add_parser("topic", help="subscribe to a ROS topic through rosbridge")
    topic.add_argument("topic", help="ROS topic name, for example /bms_soc")
    topic.add_argument("--type", dest="message_type", help="ROS message type, for example std_msgs/msg/Float32")
    topic.add_argument("--count", type=int, default=1, help="message count; 0 means stream forever")
    topic.add_argument("--timeout", type=float, default=5.0, help="seconds to wait; 0 means wait forever")
    topic.add_argument("--rosbridge-url", default=os.environ.get("ROSBRIDGE_URL") or os.environ.get("ROSBRIDGE_WS_URL"))
    topic.add_argument("--raw", action="store_true", help="print full rosbridge publish frames")
    topic.add_argument("--throttle-rate", type=int, help="rosbridge throttle_rate in milliseconds")
    topic.add_argument("--queue-length", type=int, help="rosbridge queue_length")
    topic.add_argument("--compression", help="rosbridge compression option")
    topic.add_argument("--fragment-size", type=int, help="rosbridge fragment_size")

    usb_snapshot = sub.add_parser("usb-snapshot", help="save a JPEG snapshot from usb_camera_driver")
    usb_snapshot.add_argument("target")
    usb_snapshot.add_argument("--host", default=driver_host())
    usb_snapshot.add_argument("--port", type=int, default=int(os.environ.get("NAVSDK_USB_CAMERA_PORT", "9003")))

    usb_frame = sub.add_parser("usb-frame", help="save one decoded WebRTC frame from usb_camera_driver")
    usb_frame.add_argument("target")
    usb_frame.add_argument("--host", default=driver_host())
    usb_frame.add_argument("--port", type=int, default=int(os.environ.get("NAVSDK_USB_CAMERA_PORT", "9003")))
    usb_frame.add_argument("--timeout", dest="frame_timeout", type=float, default=10.0, help="seconds to wait for a video frame")

    gimbal_snapshot = sub.add_parser("gimbal-snapshot", help="save a JPEG snapshot from gimbal_driver")
    gimbal_snapshot.add_argument("target")
    gimbal_snapshot.add_argument("--stream", choices=["raw", "ir"], default="raw")
    gimbal_snapshot.add_argument("--host", default=driver_host())
    gimbal_snapshot.add_argument("--api-port", type=int, default=int(os.environ.get("NAVSDK_GIMBAL_API_PORT", "9014")))

    gimbal_frame = sub.add_parser("gimbal-frame", help="save one decoded WebRTC frame from gimbal_driver")
    gimbal_frame.add_argument("target")
    gimbal_frame.add_argument("--stream", choices=["raw", "ir"], default="raw")
    gimbal_frame.add_argument("--host", default=driver_host())
    gimbal_frame.add_argument("--raw-port", type=int, default=int(os.environ.get("NAVSDK_GIMBAL_RAW_PORT", "9011")))
    gimbal_frame.add_argument("--ir-port", type=int, default=int(os.environ.get("NAVSDK_GIMBAL_IR_PORT", "9012")))
    gimbal_frame.add_argument("--api-port", type=int, default=int(os.environ.get("NAVSDK_GIMBAL_API_PORT", "9014")))
    gimbal_frame.add_argument("--timeout", dest="frame_timeout", type=float, default=10.0, help="seconds to wait for a video frame")

    gimbal = sub.add_parser("gimbal", help="call gimbal_driver control/status API")
    gimbal.add_argument("action", choices=["pose", "zoom", "cameras-status", "center", "stop", "zoom-in", "zoom-out"])
    gimbal.add_argument("--host", default=driver_host())
    gimbal.add_argument("--api-port", type=int, default=int(os.environ.get("NAVSDK_GIMBAL_API_PORT", "9014")))

    nb_config = sub.add_parser(
        "network-bridge-config",
        aliases=["nb-config"],
        help="write a network_bridge parameter file",
    )
    _add_network_bridge_args(nb_config)
    nb_config.add_argument("-o", "--output", required=True, help="target YAML file")

    nb_run = sub.add_parser(
        "network-bridge-run",
        aliases=["nb-run"],
        help="run network_bridge with generated parameters",
    )
    _add_network_bridge_args(nb_run)
    nb_run.add_argument("-o", "--output", help="write generated YAML here before running")
    nb_run.add_argument("--node-name", default="navsdk_network_bridge")
    nb_run.add_argument("--ros2", default="ros2")

    sub.add_parser("endpoints", help="list SDK method to HTTP endpoint mappings")

    return parser


def _dispatch(client: NavClient, args: argparse.Namespace) -> Any:
    if args.cmd == "login":
        client.login(args.username, args.password)
        return client.user_info()
    if args.cmd == "register-limited":
        return client.register_limited_user(args.username, args.password)
    if args.cmd == "call":
        return _call(client, args.method.upper(), args)
    if args.cmd in {"get", "post", "put", "delete"}:
        return _call(client, args.cmd.upper(), args)
    if args.cmd == "download":
        client.download(args.path, args.target, query=_pairs(args.query))
        return {"ok": True, "path": args.target}
    if args.cmd == "upload":
        data = _json_arg(args.data) if args.data else None
        if data is not None and not isinstance(data, dict):
            raise ValueError("--data for upload must be a JSON object")
        return client.request("POST", args.path, files={args.field: args.file}, data=data)
    if args.cmd == "sse":
        for item in client.sse(args.path, data=_json_arg(args.data) if args.data else None):
            if isinstance(item, str):
                print(item)
            else:
                print(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
        return None
    if args.cmd == "ws-url":
        return {"url": client.websocket_url(args.name)}
    if args.cmd == "topic":
        count = None if args.count == 0 else args.count
        timeout = None if args.timeout == 0 else args.timeout
        for item in client.topic_messages(
            args.topic,
            args.message_type,
            count=count,
            timeout=timeout,
            raw=args.raw,
            throttle_rate=args.throttle_rate,
            queue_length=args.queue_length,
            compression=args.compression,
            fragment_size=args.fragment_size,
            rosbridge_url=args.rosbridge_url,
        ):
            print(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
        return None
    if args.cmd == "usb-snapshot":
        path = UsbCameraWebRTCClient(host=args.host, port=args.port, timeout=client.timeout).save_snapshot(args.target)
        return {"ok": True, "path": path}
    if args.cmd == "usb-frame":
        camera = UsbCameraWebRTCClient(host=args.host, port=args.port, timeout=client.timeout)
        path = asyncio.run(camera.save_webrtc_frame_async(args.target, timeout=args.frame_timeout))
        return {"ok": True, "path": path}
    if args.cmd == "gimbal-snapshot":
        path = GimbalWebRTCClient(host=args.host, api_port=args.api_port, timeout=client.timeout).save_snapshot(args.target, stream=args.stream)
        return {"ok": True, "path": path}
    if args.cmd == "gimbal-frame":
        gimbal = GimbalWebRTCClient(
            host=args.host,
            raw_port=args.raw_port,
            ir_port=args.ir_port,
            api_port=args.api_port,
            timeout=client.timeout,
        )
        path = asyncio.run(gimbal.save_webrtc_frame_async(args.target, stream=args.stream, timeout=args.frame_timeout))
        return {"ok": True, "path": path}
    if args.cmd == "gimbal":
        gimbal = GimbalWebRTCClient(host=args.host, api_port=args.api_port, timeout=client.timeout)
        if args.action == "pose":
            return gimbal.pose()
        if args.action == "zoom":
            return gimbal.zoom()
        if args.action == "cameras-status":
            return gimbal.cameras_status()
        if args.action == "center":
            return gimbal.center()
        if args.action == "stop":
            return gimbal.stop()
        if args.action == "zoom-in":
            return gimbal.zoom_in()
        if args.action == "zoom-out":
            return gimbal.zoom_out()
        raise ValueError(f"unknown gimbal action: {args.action}")
    if args.cmd in {"network-bridge-config", "nb-config"}:
        config = _network_bridge_config(args)
        path = config.write(args.output)
        return {"ok": True, "path": path}
    if args.cmd in {"network-bridge-run", "nb-run"}:
        config = _network_bridge_config(args)
        config_path = args.output
        cleanup_path = None
        if not config_path:
            handle = tempfile.NamedTemporaryFile(prefix="navsdk-network-bridge-", suffix=".yaml", delete=False)
            cleanup_path = handle.name
            handle.close()
            config_path = cleanup_path
        process = config.start(config_path, node_name=args.node_name, ros2=args.ros2)
        try:
            return ExitCode(process.wait())
        except KeyboardInterrupt:
            process.send_signal(signal.SIGINT)
            return ExitCode(process.wait())
        finally:
            if cleanup_path:
                try:
                    os.unlink(cleanup_path)
                except OSError:
                    pass
    if args.cmd == "endpoints":
        return [{"method": name, "http": http, "path": path} for name, http, path in ENDPOINTS]
    raise ValueError(f"unknown command: {args.cmd}")


def _call(client: NavClient, method: str, args: argparse.Namespace) -> Any:
    data = _json_arg(args.data) if args.data else None
    raw = bool(args.raw)
    response = client.request(
        method,
        args.path,
        query=_pairs(args.query),
        data=data,
        headers=_pairs(args.header),
        raw=True,
    )
    if raw:
        return response.body
    return response.json()


def _json_arg(value: str) -> Any:
    if value == "-":
        value = sys.stdin.read()
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc


def _pairs(items: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"expected K=V: {item}")
        key, value = item.split("=", 1)
        result[key] = value
    return result


def _add_network_bridge_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--protocol", choices=["udp", "tcp"], default="udp")
    parser.add_argument("--topic", action="append", default=[], help="topic to forward; may be repeated")
    parser.add_argument("--local-address", default="127.0.0.1", help="UDP local address")
    parser.add_argument("--remote-address", help="UDP remote address or TCP server address")
    parser.add_argument("--receive-port", type=int, help="UDP receive port")
    parser.add_argument("--send-port", type=int, help="UDP send port")
    parser.add_argument(
        "--max-packet-size",
        type=int,
        default=1400,
        help="UDP packet size before SDK/network_bridge fragments large messages",
    )
    parser.add_argument("--role", choices=["server", "client"], help="TCP role")
    parser.add_argument("--port", type=int, help="TCP port")
    parser.add_argument("--default-rate", type=float, default=100.0)
    parser.add_argument("--zstd-level", type=int, default=3)
    parser.add_argument("--publish-stale-data", action="store_true")
    parser.add_argument("--subscribe-namespace", default="")
    parser.add_argument("--publish-namespace", default="")
    parser.add_argument("--tf-topic", action="append", default=[], help="forward TF topic with TF handling")
    parser.add_argument("--static-tf-topic", action="append", default=[], help="forward static TF topic")


def _network_bridge_config(args: argparse.Namespace) -> NetworkBridgeConfig:
    topics = list(args.topic)
    topic_options: dict[str, dict[str, Any]] = {}
    for topic in args.tf_topic:
        if topic not in topics:
            topics.append(topic)
        topic_options[topic] = {"is_tf": True, "is_static_tf": False}
    for topic in args.static_tf_topic:
        if topic not in topics:
            topics.append(topic)
        topic_options[topic] = {"is_tf": True, "is_static_tf": True}

    common = {
        "default_rate": args.default_rate,
        "default_zstd_level": args.zstd_level,
        "publish_stale_data": args.publish_stale_data,
        "subscribe_namespace": args.subscribe_namespace,
        "publish_namespace": args.publish_namespace,
        "topic_options": topic_options,
    }
    if args.protocol == "udp":
        return NetworkBridgeConfig(
            protocol="udp",
            local_address=args.local_address,
            remote_address=args.remote_address,
            receive_port=args.receive_port,
            send_port=args.send_port,
            max_packet_size=args.max_packet_size,
            topics=topics,
            **common,
        )
    return NetworkBridgeConfig(
        protocol="tcp",
        role=args.role,
        remote_address=args.remote_address,
        port=args.port,
        topics=topics,
        **common,
    )


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    raise SystemExit(main())
