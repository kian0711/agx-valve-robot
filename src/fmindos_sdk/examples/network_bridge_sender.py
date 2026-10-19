#!/usr/bin/env python3
from __future__ import annotations

from nav_sdk import NetworkBridgeConfig


ROBOT_IP = "192.168.1.10"
CLIENT_IP = "192.168.1.100"
ROBOT_RX_PORT = 5001
ROBOT_TX_PORT = 5000
TOPICS = ["/bms_soc", "/nav_event"]
CONFIG_PATH = "/tmp/navsdk-network-bridge-sender.yaml"


def main() -> None:
    config = NetworkBridgeConfig.udp_sender(
        local_address=ROBOT_IP,
        remote_address=CLIENT_IP,
        receive_port=ROBOT_RX_PORT,
        send_port=ROBOT_TX_PORT,
        topics=TOPICS,
    )
    config.write(CONFIG_PATH)
    print(" ".join(config.command(CONFIG_PATH)))


if __name__ == "__main__":
    main()
