# nav-sdk API

[English API](API.md)

## 客户端

```python
from nav_sdk import NavClient

client = NavClient()
client.login("admin", "password")
```

调用 `login()` 后，同一个 client 会在后续请求中自动携带认证信息。

可选环境变量：

- `NAV_URL`：默认 `http://127.0.0.1:8888/api/nav`
- `NAV_TIMEOUT`：请求超时时间，单位秒
- `ROSBRIDGE_URL`：可选的话题连接地址
- `NAVSDK_DRIVER_HOST`：可选的 driver 主机；默认使用 `NAV_URL` 中的主机部分

底层调用：

```python
client.request("GET", "/status")
client.json("GET", "/status/current_pose")
client.bytes("GET", "/camera/snapshot")
client.download("/camera/snapshot", "snapshot.jpg")
```

错误类型：

- `ApiError`：HTTP 返回非 2xx
- `TransportError`：网络、解码或协议错误

## HTTP 封装

命名方法是 HTTP 接口的便捷封装。除二进制接口外，默认返回解析后的 JSON 数据。

常用读取接口：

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

常用写入和运动接口：

```python
client.register_limited_user("worker", "123456")
client.nav_goto_waypoint(waypoint_id)
client.nav_stop()
client.task_run(task_id)
client.task_cancel(task_id)
client.audio_volume_set(50)
```

接口清单可在运行时读取：

```python
from nav_sdk import ENDPOINTS
```

## 话题

安装：

```bash
python3 -m pip install -e '.[topics]'
```

使用：

```python
msg = client.get_topic_message("/bms_soc", "std_msgs/msg/Float32", timeout=5)

for msg in client.topic_messages("/bms_soc", "std_msgs/msg/Float32", count=10):
    print(msg)
```

`get_topic_message()` 返回一条 ROS 消息字典。`topic_messages()` 返回迭代器。`forward_topic()` 会在收到每条消息时调用回调函数。

## Network Bridge

`NetworkBridgeConfig` 可以生成 `network_bridge` ROS2 参数文件，也可以启动 bridge 进程。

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

另一台机器上使用 `udp_receiver()`，并将收发端口对调。对于点云等大消息，建议把 `max_packet_size` 保持在 `1200` 到 `1400` 左右，让 UDP 消息在低于网络 MTU 的大小内切分。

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

接收视频帧需要安装：

```bash
python3 -m pip install -e '.[media]'
```

连续处理视频帧：

```python
async for frame in gimbal.webrtc_frames("raw"):
    image = frame.to_ndarray(format="bgr24")
    print(image.shape)
```

未安装 `media` 时，这些辅助类仍可提交 SDP offer、返回 SDP answer，并封装 driver 的 HTTP 控制接口。
