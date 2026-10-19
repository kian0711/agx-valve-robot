# nav-sdk API

[中文 API](API.zh-CN.md)

## Client

```python
from nav_sdk import NavClient

client = NavClient()
client.login("admin", "password")
```

After `login()`, the same client automatically sends authentication headers on
later requests.

Environment:

- `NAV_URL`: default `http://127.0.0.1:8888/api/nav`
- `NAV_TIMEOUT`: request timeout seconds
- `ROSBRIDGE_URL`: optional rosbridge URL
- `NAVSDK_DRIVER_HOST`: optional driver host; defaults to the host in `NAV_URL`

Low-level calls:

```python
client.request("GET", "/status")
client.json("GET", "/status/current_pose")
client.bytes("GET", "/camera/snapshot")
client.download("/camera/snapshot", "snapshot.jpg")
```

Errors:

- `ApiError`: HTTP non-2xx response
- `TransportError`: network, decoding, or protocol failure

## HTTP Wrappers

The named wrappers are thin aliases over HTTP endpoints. They return decoded
JSON unless the endpoint returns bytes.

Common read calls:

```python
client.user_info()
client.maps_list(summary=True)
client.waypoints(map_id, summary=True)
client.nav_state()
client.status_current_pose()
client.tasks()
client.reports()
client.wifi_status()
client.system_info()
```

Common write/move calls:

```python
client.register_limited_user("worker", "123456")
client.nav_goto_waypoint(waypoint_id)
client.nav_stop()
client.task_run(task_id)
client.task_cancel(task_id)
client.audio_volume_set(50)
```

The endpoint inventory is available at runtime:

```python
from nav_sdk import ENDPOINTS
```

## Topics

Install:

```bash
python3 -m pip install -e '.[topics]'
```

Use:

```python
msg = client.get_topic_message("/bms_soc", "std_msgs/msg/Float32", timeout=5)

for msg in client.topic_messages("/bms_soc", "std_msgs/msg/Float32", count=10):
    print(msg)
```

`get_topic_message()` returns one ROS message dict. `topic_messages()` returns
an iterator. `forward_topic()` calls a callback for each message.

## Network Bridge

`NetworkBridgeConfig` writes `network_bridge` ROS2 parameter files and can start
the bridge process.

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
```

Use `udp_receiver()` on the other machine with the ports reversed. For large
messages such as point clouds, keep `max_packet_size` around `1200` to `1400`
so UDP messages are split before they hit the network MTU.

## Driver WebRTC

```python
from nav_sdk import GimbalWebRTCClient, UsbCameraWebRTCClient

camera = UsbCameraWebRTCClient()
answer = camera.offer(offer_sdp)
camera.save_snapshot("/tmp/usb-camera.jpg")
camera.save_webrtc_frame("/tmp/usb-camera-frame.jpg")
camera.recording_status()

gimbal = GimbalWebRTCClient()
answer = gimbal.raw_offer(offer_sdp)
answer = gimbal.ir_offer(offer_sdp)
gimbal.pose()
gimbal.center()
gimbal.save_snapshot("/tmp/gimbal-ir.jpg", stream="ir")
gimbal.save_webrtc_frame("/tmp/gimbal-ir-frame.jpg", stream="ir")
```

Frame receiving requires:

```bash
python3 -m pip install -e '.[media]'
```

Continuous frame processing:

```python
async for frame in gimbal.webrtc_frames("raw"):
    image = frame.to_ndarray(format="bgr24")
    print(image.shape)
```

Without the media extra, these helpers still post SDP offers, return SDP
answers, and wrap the drivers' HTTP control APIs.
