# nav-sdk

[中文文档](README.zh-CN.md)

Python SDK and CLI for the FISHNAV navigation controller.

## Install

```bash
cd nav_sdk
python3 -m pip install -e .
```

Install rosbridge topic support:

```bash
python3 -m pip install -e '.[topics]'
```

If editable install reports a missing `build_editable` hook on an older system,
upgrade the packaging tools first:

```bash
python3 -m pip install -U pip setuptools wheel
python3 -m pip install -e '.[topics]'
```

The built-in WebRTC signaling helpers use only the base SDK. Install `media`
if Python needs to receive and decode WebRTC video frames:

```bash
python3 -m pip install -e '.[media]'
```

Or use it without installing:

```bash
cd nav_sdk
python3 -m nav_sdk.cli --help
```

See `API.md` for the public Python API summary.

## Optional Environment Defaults

```bash
export NAV_URL=http://127.0.0.1:8888/api/nav
export ROSBRIDGE_URL=ws://127.0.0.1:8888/api/rt
```

You can also pass URLs, credentials, hosts, ports, topics, and file paths
directly in code. The example scripts keep these values as constants near the
top of each file.

Driver clients use an explicit `host=` argument when provided. Otherwise they
can fall back to `NAVSDK_DRIVER_HOST`, then the host part of `NAV_URL`, then
`127.0.0.1`.

Login:

```bash
navsdk login admin password
navsdk register-limited worker 123456
navsdk --username admin --password password get /status
```

## CLI

```bash
navsdk --username admin --password password get /maps/list -q summary=1
navsdk --username admin --password password post /nav/start -d '{"map_id":1}'
navsdk --username admin --password password post /nav/goto_waypoint -d '{"waypoint_id":101}'
navsdk --username admin --password password download /maps/1/export map-1.navmap.zip
navsdk --username admin --password password upload /maps/import map-1.navmap.zip
navsdk --username admin --password password sse /audio_tasks/run_stream -d '{"key":"welcome01","text":"hello"}'
navsdk --username admin --password password ws-url events
navsdk --username admin --password password topic /bms_soc --type std_msgs/msg/Float32 --count 1
navsdk usb-snapshot /tmp/usb-camera.jpg
navsdk gimbal-snapshot /tmp/gimbal-ir.jpg --stream ir
navsdk usb-frame /tmp/usb-camera-frame.jpg
navsdk gimbal-frame /tmp/gimbal-ir-frame.jpg --stream ir
navsdk gimbal pose
navsdk nb-config --topic /bms_soc --topic /nav_event --local-address 192.168.1.2 --remote-address 192.168.1.3 --receive-port 5001 --send-port 5000 -o robot.yaml
navsdk nb-run --topic /livox/lidar --local-address 192.168.1.2 --remote-address 192.168.1.3 --receive-port 5001 --send-port 5000 --max-packet-size 1400
navsdk --username admin --password password endpoints
```

All output is stdout. Errors are stderr plus non-zero exit.

## Python

Login:

```python
from nav_sdk import NavClient

client = NavClient()
client.login("admin", "password")
```

Read state:

```python
from nav_sdk import NavClient

client = NavClient()
client.login("admin", "password")

print(client.maps_list(summary=True))
print(client.nav_state())
print(client.status_current_pose())
```

Move to a waypoint:

```python
from nav_sdk import NavClient

client = NavClient()
client.login("admin", "password")
client.nav_goto_waypoint(101)
```

Examples:

```bash
python3 examples/login.py
python3 examples/status.py
python3 examples/maps_and_waypoints.py
python3 examples/create_map_waypoint_nav.py
python3 examples/topic_once.py
python3 examples/topic_stream.py
python3 examples/usb_camera_snapshot.py
python3 examples/gimbal_camera.py
python3 examples/usb_camera_webrtc_frame.py
python3 examples/gimbal_webrtc_frame.py
python3 examples/webrtc_frame_stream.py
python3 examples/webrtc_offer.py
python3 examples/network_bridge_sender.py
python3 examples/network_bridge_receiver.py
```

## Topics

```python
from nav_sdk import NavClient

client = NavClient()
client.login("admin", "password")

print(client.get_topic_message("/bms_soc", "std_msgs/msg/Float32", timeout=5))

for msg in client.topic_messages("/bms_soc", "std_msgs/msg/Float32", count=10, timeout=30):
    print(msg)
```

Use `ROSBRIDGE_URL` or pass `rosbridge_url=` to connect directly to
`ws://127.0.0.1:9090`.

## Users

Create a limited user with an authenticated admin/navsys client:

```python
admin = NavClient()
admin.login("admin", "password")
admin.register_limited_user("worker", "123456")

worker = NavClient()
worker.login("worker", "123456")
```

Current server code exposes limited-user creation behind admin/navsys
authorization. There is no anonymous public registration endpoint in the
backend.

## Raw Calls

```python
client.json("GET", "/status/current_pose")
client.json("POST", "/maps/1/waypoints/copy_from/2", data={})
client.json("DELETE", "/maps/1/waypoints/clear")
```

## WebSocket URLs

```python
print(client.websocket_url("events"))
print(client.rosbridge_url())
```

## Driver WebRTC

The USB camera driver exposes WebRTC signaling on `http://<host>:9003/offer`.
The gimbal driver exposes raw video on `http://<host>:9011/offer`, IR video on
`http://<host>:9012/offer`, and gimbal control/status on `http://<host>:9014`.

```python
from nav_sdk import GimbalWebRTCClient, UsbCameraWebRTCClient

camera = UsbCameraWebRTCClient()
camera.save_snapshot("/tmp/usb-camera.jpg")

gimbal = GimbalWebRTCClient()
print(gimbal.pose())
gimbal.save_snapshot("/tmp/gimbal-raw.jpg", stream="raw")
gimbal.save_snapshot("/tmp/gimbal-ir.jpg", stream="ir")
```

For a WebRTC player, create an SDP offer with a browser or aiortc, then post it:

```python
answer = camera.offer(offer_sdp)
answer = gimbal.raw_offer(offer_sdp)
answer = gimbal.ir_offer(offer_sdp)
```

To receive video frames directly in Python, install the media extra:

```bash
python3 -m pip install -e '.[media]'
```

Then use the receiver helpers:

```python
from nav_sdk import GimbalWebRTCClient, UsbCameraWebRTCClient

camera = UsbCameraWebRTCClient()
camera.save_webrtc_frame("/tmp/usb-frame.jpg")

gimbal = GimbalWebRTCClient()
gimbal.save_webrtc_frame("/tmp/gimbal-raw-frame.jpg", stream="raw")
gimbal.save_webrtc_frame("/tmp/gimbal-ir-frame.jpg", stream="ir")
```

For continuous processing:

```python
import asyncio
from nav_sdk import GimbalWebRTCClient

async def main():
    async for frame in GimbalWebRTCClient().webrtc_frames("raw"):
        image = frame.to_ndarray(format="bgr24")
        print(image.shape)

asyncio.run(main())
```

The SDK handles driver signaling, snapshots, controls, recordings, and optional
Python frame receiving. Browser playback still belongs in the browser WebRTC
stack.

## Network Bridge

For ROS2-to-ROS2 topic forwarding, install `network_bridge` on both machines:

```bash
sudo apt install ros-$ROS_DISTRO-network-bridge
```

If apt cannot find the package, build it from source:

```bash
source /opt/ros/$ROS_DISTRO/setup.bash
sudo apt update
sudo apt install -y git python3-colcon-common-extensions python3-rosdep pkg-config libboost-system-dev libzstd-dev

mkdir -p ~/network_bridge_ws/src
git clone https://github.com/brow1633/network_bridge.git ~/network_bridge_ws/src/network_bridge
cd ~/network_bridge_ws
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install --packages-select network_bridge
source install/setup.bash
```

Robot side: subscribe local ROS2 topics and send them over UDP:

```bash
navsdk nb-run \
  --topic /bms_soc \
  --topic /nav_event \
  --local-address 192.168.1.2 \
  --remote-address 192.168.1.3 \
  --receive-port 5001 \
  --send-port 5000 \
  --max-packet-size 1400
```

Client/base-station side: receive and republish as local ROS2 topics:

```bash
navsdk nb-run \
  --local-address 192.168.1.3 \
  --remote-address 192.168.1.2 \
  --receive-port 5000 \
  --send-port 5001 \
  --max-packet-size 1400

ros2 topic echo /bms_soc
```

Python:

```python
from nav_sdk import NetworkBridgeConfig

config = NetworkBridgeConfig.udp_sender(
    local_address="192.168.1.2",
    remote_address="192.168.1.3",
    receive_port=5001,
    send_port=5000,
    topics=["/bms_soc", "/nav_event"],
    max_packet_size=1400,
)
config.write("/tmp/navsdk-network-bridge.yaml")
print(config.command("/tmp/navsdk-network-bridge.yaml"))
```

Use UDP for telemetry and high-rate sensor streams. Use TCP for low-rate data
where reliable delivery matters more than latency. For large messages such as
point clouds, keep `max_packet_size` around `1200` to `1400` on both sides so
UDP messages are split before they hit the network MTU. `network_bridge` does
not encrypt traffic; use a VPN on untrusted networks.
