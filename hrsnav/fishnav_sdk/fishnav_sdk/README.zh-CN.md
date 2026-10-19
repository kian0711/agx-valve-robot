# nav-sdk

[English README](README.md)

`nav-sdk` 是 FISHNAV 导航控制器的 Python SDK 与命令行工具。

## 安装

```bash
cd nav_sdk
python3 -m pip install -e .
```

安装 rosbridge 话题支持：

```bash
python3 -m pip install -e '.[topics]'
```

如果较旧系统提示缺少 `build_editable` hook，先升级打包工具：

```bash
python3 -m pip install -U pip setuptools wheel
python3 -m pip install -e '.[topics]'
```

内置 WebRTC 信令辅助功能只需要基础 SDK。如果 Python 需要接收并解码 WebRTC 视频帧，安装 `media`：

```bash
python3 -m pip install -e '.[media]'
```

也可以不安装，直接在仓库目录中运行：

```bash
cd nav_sdk
python3 -m nav_sdk.cli --help
```

公共 Python API 摘要见 [API.md](API.md)，更完整的分类文档见 [doc](doc) 目录。

## 可选环境变量默认值

```bash
export NAV_URL=http://127.0.0.1:8888/api/nav
export ROSBRIDGE_URL=ws://127.0.0.1:8888/api/rt
```

环境变量不是必须的。URL、账号密码、主机、端口、话题和文件路径都可以直接在代码里传入。`examples` 目录中的示例脚本把这些值放在文件顶部的常量中，用户打开文件修改即可。

Driver 客户端优先使用显式传入的 `host=` 参数；如果未传入，会依次尝试 `NAVSDK_DRIVER_HOST`、`NAV_URL` 中的主机部分，最后使用 `127.0.0.1`。

## 命令行

登录与用户：

```bash
navsdk login admin password
navsdk register-limited worker 123456
navsdk --username admin --password password get /status
```

常用接口：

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

正常输出走 stdout，错误输出走 stderr，并返回非 0 退出码。

## Python 用法

登录：

```python
from nav_sdk import NavClient

client = NavClient("http://127.0.0.1:8888/api/nav")
client.login("admin", "password")
```

读取状态：

```python
from nav_sdk import NavClient

client = NavClient("http://127.0.0.1:8888/api/nav")
client.login("admin", "password")

print(client.maps_list(summary=True))
print(client.nav_state())
print(client.status_current_pose())
```

导航到路点：

```python
from nav_sdk import NavClient

client = NavClient("http://127.0.0.1:8888/api/nav")
client.login("admin", "password")
client.nav_goto_waypoint(101)
```

## 示例

示例脚本位于 `examples/`。每个示例都把可修改配置放在文件顶部，不需要提前导出环境变量。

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

其中 `examples/create_map_waypoint_nav.py` 展示完整流程：新建地图、添加路点、完成建图、启动导航、导航到路点。会移动机器人或云台的示例默认有文件内确认开关，例如 `CONFIRM_MOVE = False`，实际运行前请确认现场安全后改为 `True`。

## 话题

```python
from nav_sdk import NavClient

client = NavClient("http://127.0.0.1:8888/api/nav")
client.login("admin", "password")

print(client.get_topic_message("/bms_soc", "std_msgs/msg/Float32", timeout=5))

for msg in client.topic_messages("/bms_soc", "std_msgs/msg/Float32", count=10, timeout=30):
    print(msg)
```

可以使用 `ROSBRIDGE_URL`，也可以传入 `rosbridge_url=` 直接连接到 `ws://127.0.0.1:9090`。

## 用户

使用已登录的 admin/navsys 客户端创建受限用户：

```python
from nav_sdk import NavClient

admin = NavClient("http://127.0.0.1:8888/api/nav")
admin.login("admin", "password")
admin.register_limited_user("worker", "123456")

worker = NavClient("http://127.0.0.1:8888/api/nav")
worker.login("worker", "123456")
```

当前服务端代码中，受限用户创建接口需要 admin/navsys 权限。后端没有匿名公开注册接口。

## 原始接口调用

如果某个接口暂时没有命名封装，可以直接调用 HTTP 方法：

```python
client.json("GET", "/status/current_pose")
client.json("POST", "/maps/1/waypoints/copy_from/2", data={})
client.json("DELETE", "/maps/1/waypoints/clear")
```

## WebSocket 地址

```python
print(client.websocket_url("events"))
print(client.rosbridge_url())
```

## Driver WebRTC

USB 相机 driver 的 WebRTC 信令地址为 `http://<host>:9003/offer`。
云台 driver 的 raw 视频地址为 `http://<host>:9011/offer`，IR 视频地址为 `http://<host>:9012/offer`，云台控制和状态地址为 `http://<host>:9014`。

```python
from nav_sdk import GimbalWebRTCClient, UsbCameraWebRTCClient

camera = UsbCameraWebRTCClient("127.0.0.1")
camera.save_snapshot("/tmp/usb-camera.jpg")

gimbal = GimbalWebRTCClient("127.0.0.1")
print(gimbal.pose())
gimbal.save_snapshot("/tmp/gimbal-raw.jpg", stream="raw")
gimbal.save_snapshot("/tmp/gimbal-ir.jpg", stream="ir")
```

浏览器或 aiortc 创建 SDP offer 后，可以提交给 driver：

```python
answer = camera.offer(offer_sdp)
answer = gimbal.raw_offer(offer_sdp)
answer = gimbal.ir_offer(offer_sdp)
```

如果需要在 Python 中直接接收视频帧，安装 `media`：

```bash
python3 -m pip install -e '.[media]'
```

然后使用接收辅助函数：

```python
from nav_sdk import GimbalWebRTCClient, UsbCameraWebRTCClient

camera = UsbCameraWebRTCClient("127.0.0.1")
camera.save_webrtc_frame("/tmp/usb-frame.jpg")

gimbal = GimbalWebRTCClient("127.0.0.1")
gimbal.save_webrtc_frame("/tmp/gimbal-raw-frame.jpg", stream="raw")
gimbal.save_webrtc_frame("/tmp/gimbal-ir-frame.jpg", stream="ir")
```

连续处理视频帧：

```python
import asyncio
from nav_sdk import GimbalWebRTCClient

async def main():
    async for frame in GimbalWebRTCClient("127.0.0.1").webrtc_frames("raw"):
        image = frame.to_ndarray(format="bgr24")
        print(image.shape)

asyncio.run(main())
```

SDK 可以处理 driver 信令、截图、控制、录像，以及可选的 Python 视频帧接收。浏览器播放仍应使用浏览器自己的 WebRTC 栈。

## Network Bridge

用于 ROS2 到 ROS2 的话题转发时，需要在两台机器上安装 `network_bridge`：

```bash
sudo apt install ros-$ROS_DISTRO-network-bridge
```

如果 apt 找不到该包，可以从源码构建：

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

机器人端：订阅本机 ROS2 话题并通过 UDP 发送：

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

客户端或基站端：接收并重新发布为本机 ROS2 话题：

```bash
navsdk nb-run \
  --local-address 192.168.1.3 \
  --remote-address 192.168.1.2 \
  --receive-port 5000 \
  --send-port 5001 \
  --max-packet-size 1400

ros2 topic echo /bms_soc
```

Python：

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

遥测和高频传感器流建议使用 UDP。低频且更关心可靠性的场景可使用 TCP。点云等大消息建议两端都把 `max_packet_size` 保持在 `1200` 到 `1400` 左右，让 UDP 消息在低于网络 MTU 的大小内切分。`network_bridge` 不加密流量，不可信网络中请配合 VPN 使用。
