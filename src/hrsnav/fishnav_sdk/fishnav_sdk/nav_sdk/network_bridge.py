from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class NetworkBridgeError(RuntimeError):
    """Raised when network_bridge cannot be configured or launched."""


@dataclass(slots=True)
class NetworkBridgeConfig:
    protocol: str = "udp"
    topics: list[str] = field(default_factory=list)
    local_address: str = "127.0.0.1"
    remote_address: str | None = None
    receive_port: int | None = None
    send_port: int | None = None
    max_packet_size: int = 1400
    role: str | None = None
    port: int | None = None
    default_rate: float = 100.0
    default_zstd_level: int = 3
    publish_stale_data: bool = False
    subscribe_namespace: str = ""
    publish_namespace: str = ""
    topic_options: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def udp_sender(
        cls,
        *,
        local_address: str,
        remote_address: str,
        receive_port: int,
        send_port: int,
        topics: list[str],
        **kwargs: Any,
    ) -> "NetworkBridgeConfig":
        return cls(
            protocol="udp",
            local_address=local_address,
            remote_address=remote_address,
            receive_port=receive_port,
            send_port=send_port,
            topics=list(topics),
            **kwargs,
        )

    @classmethod
    def udp_receiver(
        cls,
        *,
        local_address: str,
        remote_address: str,
        receive_port: int,
        send_port: int,
        **kwargs: Any,
    ) -> "NetworkBridgeConfig":
        return cls(
            protocol="udp",
            local_address=local_address,
            remote_address=remote_address,
            receive_port=receive_port,
            send_port=send_port,
            topics=[],
            **kwargs,
        )

    @classmethod
    def tcp_server(
        cls,
        *,
        port: int,
        topics: list[str] | None = None,
        **kwargs: Any,
    ) -> "NetworkBridgeConfig":
        return cls(protocol="tcp", role="server", port=port, topics=list(topics or []), **kwargs)

    @classmethod
    def tcp_client(
        cls,
        *,
        remote_address: str,
        port: int,
        topics: list[str] | None = None,
        **kwargs: Any,
    ) -> "NetworkBridgeConfig":
        return cls(
            protocol="tcp",
            role="client",
            remote_address=remote_address,
            port=port,
            topics=list(topics or []),
            **kwargs,
        )

    def validate(self) -> None:
        protocol = self.protocol.lower()
        if protocol not in {"udp", "tcp"}:
            raise ValueError("protocol must be udp or tcp")
        for topic in self.topics:
            _topic(topic)
        for topic in self.topic_options:
            _topic(topic)
        if self.default_rate <= 0:
            raise ValueError("default_rate must be > 0")
        if not 1 <= int(self.default_zstd_level) <= 22:
            raise ValueError("default_zstd_level must be between 1 and 22")
        if protocol == "udp":
            _address("local_address", self.local_address)
            _address("remote_address", self.remote_address)
            _port("receive_port", self.receive_port)
            _port("send_port", self.send_port)
            if not 21 <= int(self.max_packet_size) <= 65000:
                raise ValueError("max_packet_size must be between 21 and 65000")
            return
        if self.role not in {"server", "client"}:
            raise ValueError("tcp role must be server or client")
        _port("port", self.port)
        if self.role == "client":
            _address("remote_address", self.remote_address)

    def to_yaml(self) -> str:
        self.validate()
        protocol = self.protocol.lower()
        params: dict[str, Any] = {
            "network_interface": f"network_bridge::{protocol.title()}Interface",
            f"{protocol.title()}Interface": self._interface_config(protocol),
            "default_rate": float(self.default_rate),
            "default_zstd_level": int(self.default_zstd_level),
            "publish_stale_data": bool(self.publish_stale_data),
        }
        if self.topics:
            params["topics"] = [_topic(topic) for topic in self.topics]
        if self.subscribe_namespace:
            params["subscribe_namespace"] = self.subscribe_namespace
        if self.publish_namespace:
            params["publish_namespace"] = self.publish_namespace
        for topic, options in self.topic_options.items():
            params[_topic(topic)] = dict(options)

        lines = ["/**/*:", "  ros__parameters:"]
        for key, value in params.items():
            _emit(lines, 4, key, value)
        return "\n".join(lines) + "\n"

    def write(self, path: str | os.PathLike[str]) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_yaml(), encoding="utf-8")
        return os.fspath(target)

    def command(
        self,
        config_path: str | os.PathLike[str],
        *,
        node_name: str = "navsdk_network_bridge",
        ros2: str = "ros2",
    ) -> list[str]:
        return network_bridge_command(config_path, node_name=node_name, ros2=ros2)

    def start(
        self,
        config_path: str | os.PathLike[str] | None = None,
        *,
        node_name: str = "navsdk_network_bridge",
        ros2: str = "ros2",
        stdout: Any = None,
        stderr: Any = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.Popen[bytes]:
        if config_path is None:
            config_path = _temp_config_path()
        self.write(config_path)
        return start_network_bridge(
            config_path,
            node_name=node_name,
            ros2=ros2,
            stdout=stdout,
            stderr=stderr,
            env=env,
        )

    def _interface_config(self, protocol: str) -> dict[str, Any]:
        if protocol == "udp":
            return {
                "local_address": self.local_address,
                "receive_port": int(self.receive_port or 0),
                "remote_address": self.remote_address,
                "send_port": int(self.send_port or 0),
                "max_packet_size": int(self.max_packet_size),
            }
        data: dict[str, Any] = {"role": self.role, "port": int(self.port or 0)}
        if self.role == "client":
            data["remote_address"] = self.remote_address
        return data


def network_bridge_command(
    config_path: str | os.PathLike[str],
    *,
    node_name: str = "navsdk_network_bridge",
    ros2: str = "ros2",
) -> list[str]:
    return [
        ros2,
        "run",
        "network_bridge",
        "network_bridge",
        "--ros-args",
        "--params-file",
        os.fspath(config_path),
        "-r",
        f"__node:={node_name}",
    ]


def start_network_bridge(
    config_path: str | os.PathLike[str],
    *,
    node_name: str = "navsdk_network_bridge",
    ros2: str = "ros2",
    stdout: Any = None,
    stderr: Any = None,
    env: dict[str, str] | None = None,
) -> subprocess.Popen[bytes]:
    if shutil.which(ros2) is None:
        raise NetworkBridgeError(f"{ros2!r} not found; source ROS first or install ROS 2")
    command = network_bridge_command(config_path, node_name=node_name, ros2=ros2)
    try:
        return subprocess.Popen(command, stdout=stdout, stderr=stderr, env=env)
    except OSError as exc:
        raise NetworkBridgeError(f"failed to start network_bridge: {exc}") from exc


def _temp_config_path() -> str:
    fd, path = tempfile.mkstemp(prefix="navsdk-network-bridge-", suffix=".yaml")
    os.close(fd)
    return path


def _emit(lines: list[str], indent: int, key: str, value: Any) -> None:
    prefix = " " * indent + _key(key)
    if isinstance(value, dict):
        lines.append(f"{prefix}:")
        for child_key, child_value in value.items():
            _emit(lines, indent + 2, str(child_key), child_value)
        return
    if isinstance(value, list):
        lines.append(f"{prefix}:")
        for item in value:
            if isinstance(item, dict):
                lines.append(" " * (indent + 2) + "-")
                for child_key, child_value in item.items():
                    _emit(lines, indent + 4, str(child_key), child_value)
            else:
                lines.append(" " * (indent + 2) + f"- {_scalar(item)}")
        return
    lines.append(f"{prefix}: {_scalar(value)}")


def _key(value: str) -> str:
    if value.startswith("/"):
        return value
    return value


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if value is None:
        return "null"
    return json.dumps(str(value), ensure_ascii=False)


def _topic(topic: str) -> str:
    topic = str(topic).strip()
    if not topic.startswith("/"):
        raise ValueError(f"topic must start with '/': {topic!r}")
    return topic


def _address(name: str, value: str | None) -> None:
    if not value:
        raise ValueError(f"{name} is required")


def _port(name: str, value: int | None) -> None:
    if value is None or not 1 <= int(value) <= 65535:
        raise ValueError(f"{name} must be between 1 and 65535")
