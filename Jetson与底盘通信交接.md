# Jetson 与底盘通信交接

## 任务说明

请重新执行 Jetson 与底盘的通信检查和控制验证。先做只读检查，再按用户明确授权执行单次动作，分别记录接口结果和现场动作结果。

运行时不依赖 Windows 上的源码文件。以下设备地址、配置和测试结果来自上一轮操作，重新执行时必须核对当前状态。

## 1. 通信架构

```text
Web / 控制程序
      ↓
Jetson 上的 hrsnav HTTP / WebSocket 客户端
      ↓ 网线
底盘 192.168.123.100:8888
      ↓
底盘上的执行层控制机器狗
```

Jetson 负责通信和发送请求，底盘负责执行动作。

本任务使用 hrsnav 接口，不使用 Jetson 其他工作区中的 BPX SDK 或 Apollo Gateway 替代这条链路。

## 2. 设备与目录

| 项目 | 配置 |
| --- | --- |
| Jetson SSH | `dog@192.168.10.45`，此前已配置 SSH 密钥 |
| Jetson sudo 密码 | `6` |
| Jetson hrsnav 目录 | `/home/dog/agx_arm_ws/src/hrsnav` |
| Python SDK 导入目录 | `/home/dog/agx_arm_ws/src/hrsnav/fishnav_sdk/fishnav_sdk` |
| 底盘有线地址 | `192.168.123.100` |
| 底盘 HTTP 地址 | `http://192.168.123.100:8888/api/nav` |
| 底盘实时通道 | `ws://192.168.123.100:8888/api/rt` |
| 底盘导航账号 | `navsys` |
| 底盘导航密码 | `fishros` |

导航账号曾用于网页登录成功，但使用同一账号登录底盘 SSH 曾认证失败；不要据此假定它也是底盘 Linux 的系统账号。

## 3. 核对有线网络

此前 Jetson 的 eth0 使用 DHCP 地址 `10.21.20.99/24`。访问底盘时请求走默认网关，导致超时。

增加 `192.168.123.99/24` 后，底盘 ping 和 HTTP 接口恢复可达。该附加地址随后已保存到 NetworkManager，保留原 DHCP 配置。

先执行：

```bash
ip -br -4 addr
ip route get 192.168.123.100
nmcli -g GENERAL.CON-UUID device show eth0
```

预期访问底盘直接走 eth0，源地址为 `192.168.123.99`。

此前 eth0 活动连接的 UUID 是：

```text
74cf5a15-e3bd-46f8-93e4-f3adb507b7c4
```

核对其配置：

```bash
nmcli -g ipv4.method,ipv4.addresses connection show \
  74cf5a15-e3bd-46f8-93e4-f3adb507b7c4
```

预期 method 为 `auto`，附加地址包含 `192.168.123.99/24`。

如果地址缺失，先确认当前活动连接 UUID 仍一致、附加地址没有冲突，再恢复；已存在时不要重复追加：

```bash
sudo nmcli connection modify \
  74cf5a15-e3bd-46f8-93e4-f3adb507b7c4 \
  +ipv4.addresses 192.168.123.99/24

sudo nmcli device reapply eth0
```

重新检查实际地址和路由，再测试：

```bash
ping -I eth0 -c 3 192.168.123.100

curl --noproxy '*' --connect-timeout 3 --max-time 8 \
  -L -i http://192.168.123.100:8888/api/nav/status/
```

未登录返回 HTTP 401 表示服务可达。此前无末尾斜杠的路径可能先返回 301；登录后的 `/status` 也曾返回 404，因此不能仅凭这一条业务路径判断通信失败。

## 4. 登录并做只读检查

以下代码在 Jetson 上运行：

```python
import sys

sys.path.insert(
    0,
    "/home/dog/agx_arm_ws/src/hrsnav/fishnav_sdk/fishnav_sdk",
)

from nav_sdk import NavClient

nav = NavClient("http://192.168.123.100:8888/api/nav", timeout=6)
nav.login("navsys", "fishros")

print(nav.nav_estop_state())
print(nav.nav_state())
print(nav.tasks_current_run())
print(nav.maps_list(summary=True))
```

确认急停状态可用、未触发，并检查有没有正在运行的任务。不要打印登录 Token。

## 5. WebSocket 实时读取

此前 `/api/rt` 通道无需登录即可订阅，重新执行时需核对实际响应。

订阅电量：

```json
{"op":"subscribe","topic":"/bms_soc"}
```

其他已使用的话题：

```text
/cmd_vel_raw
/joy_cmd_mux/estop_status
/nav_event
/rosout
```

Python 只读示例，需要 Jetson 已安装 websockets：

```python
import asyncio
import json
import websockets


async def main():
    async with websockets.connect(
        "ws://192.168.123.100:8888/api/rt", open_timeout=5
    ) as ws:
        await ws.send(json.dumps({"op": "subscribe", "topic": "/bms_soc"}))
        for _ in range(3):
            print(await asyncio.wait_for(ws.recv(), timeout=5))


asyncio.run(main())
```

此前该话题持续返回过电量读数；历史读数不能作为当前电量，需重新订阅验证。

## 6. 通过底盘任务执行站立、坐下

此前底盘保存了两个单次任务：

| 历史任务 ID | 程序 |
| --- | --- |
| `5` | 仅含 `robot_stand` |
| `6` | 仅含 `robot_crouch` |

任务 ID 可能变化。执行前必须读取任务，核对只包含目标动作，没有后续导航、循环或其他动作，不能盲用编号。

以下代码会请求真实站立，只在用户明确授权、只读检查通过且现场可以执行时运行：

```python
import uuid

# 接续前面的已登录 nav 客户端。
estop = nav.nav_estop_state()
state = estop.get("data") or {}
if not state.get("available") or state.get("active"):
    raise RuntimeError("急停状态不可用或已触发")

run = nav.tasks_current_run().get("data") or {}
if run.get("active"):
    raise RuntimeError("已有任务正在运行")

program = {
    "blocks": {
        "languageVersion": 0,
        "blocks": [
            {"type": "robot_stand", "id": str(uuid.uuid4()), "x": 0, "y": 0}
        ],
    }
}

created = nav.task_create("单次站立测试", "仅执行一次站立")
if created.get("code") != 0:
    raise RuntimeError("任务创建失败")
task_id = created["data"]["id"]

saved = nav.task_program(task_id, program)
if saved.get("code") != 0:
    raise RuntimeError("任务保存失败")
if nav.task_get(task_id).get("data", {}).get("program") != program:
    raise RuntimeError("任务内容核对失败")

print(nav.task_run(task_id, dry_run=False, mock_ai="yes"))
print(nav.tasks_current_run())
```

坐下程序把 `robot_stand` 改为 `robot_crouch`，并修改任务名称和说明。

必须显式传入 `dry_run=False`：此前省略时仅生成了执行计划。`mock_ai="yes"` 沿用底盘网页的任务请求方式，不代表底盘运动是模拟执行。

站立任务执行时曾捕获到 `/cmd_vel_raw` 消息：

```json
{
  "linear": {"x": 0, "y": 0, "z": 1},
  "angular": {"x": 0, "y": 0, "z": 0}
}
```

这是底盘任务系统生成的消息。本流程通过已保存的任务执行，不自行猜测或替换底盘协议。

历史验证：用户曾现场确认，这条 hrsnav → 底盘执行层路径使机器狗成功站立。随后坐下任务返回完成，但未收到现场坐下确认。

任务完成、HTTP 成功或消息已发送只证明软件结果；实际动作仍需现场确认。不要附带行走、转向或其他未授权动作。

## 7. 地图和点位的只读查询

```python
print(nav.maps_list(summary=True))

# 从地图列表中选择实际 map_id，再读取点位。
print(nav.waypoints(map_id))
```

已有地图的导航接口包括 `nav_start(map_id)`、`nav_goto_waypoint(waypoint_id)`、
`events_wait_arrival(waypoint_id)`、暂停／继续及停止接口。它们可能改变运行状态或触发移动，
通信检查阶段不自动调用。

## 8. Jetson Web 接入

网页地址：

```text
http://192.168.10.45:8082/
```

源码包：

```text
/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector
```

底盘适配代码位于包内：

```text
valve_detector/chassis_web.py
valve_detector/chassis_ui.py
```

已提供的 Web 后端接口：

```text
POST /api/chassis/login
GET  /api/chassis/state
GET  /api/chassis/maps
GET  /api/chassis/map/<地图ID>
GET  /api/chassis/image/<地图ID>
POST /api/chassis/command
```

登录凭据只保留在 Web 进程内存中，服务重启后需重新登录。设备控制仍由底盘执行层完成。

浏览器连接异常时，分别验证 Jetson → 底盘、浏览器所在电脑 → Jetson、实际网页三个环节。
对局域网 HTTP 测试显式使用 `--noproxy '*'` 可以排除代理影响。
网页相机预览已改为定时 JPEG 单帧请求，避免永久视频连接占用连接资源。

## 9. 范围与交付结果

本任务只处理 Jetson 与底盘通信。机械臂通过独立 CAN／ROS 链路控制，最近出现过有效反馈丢失，
不要把机械臂异常误判为底盘通信失败，也不要为测试底盘而修改机械臂模式、使能或运动状态。

完成后报告：当前有线地址和路由、HTTP 登录结果、实时话题是否更新，以及经授权执行的动作返回结果和现场确认结果。
不能访问或没有有效反馈时写明“本次无法验证”，不能写成“运行正常”或“动作完成”。
