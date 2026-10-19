#!/usr/bin/env python3
from __future__ import annotations

from nav_sdk import NetworkBridgeConfig


CLIENT_IP = "192.168.1.100"
ROBOT_IP = "192.168.1.10"
CLIENT_RX_PORT = 5000
CLIENT_TX_PORT = 5001
CONFIG_PATH = "/tmp/navsdk-network-bridge-receiver.yaml"


def main() -> None:
    config = NetworkBridgeConfig.udp_receiver(
        local_address=CLIENT_IP,
        remote_address=ROBOT_IP,
        receive_port=CLIENT_RX_PORT,
        send_port=CLIENT_TX_PORT,
    )
    config.write(CONFIG_PATH)
    print(" ".join(config.command(CONFIG_PATH)))


if __name__ == "__main__":
    main()
