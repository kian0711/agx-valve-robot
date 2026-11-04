# 小狗开阀门项目：使用、部署与维护教程

> 更新日期：2026-10-18（北京时间）。本教程依据本地工程、当天 Jetson 的运行代码、启动脚本及 systemd 配置整理。
> 主系统是 Jetson 的 `agx_arm_ws`，不是 Windows 上的旧版 `nero_web`。设备地址、串号、CAN 通道和记录位置属于当前这套设备，更换硬件后需要重新核对。

## 目录

1. [项目组成与数据流](#1-项目组成与数据流)
2. [地址与页面入口](#2-地址与页面入口)
3. [目录与功能包](#3-目录与功能包)
4. [日常开机与操作顺序](#4-日常开机与操作顺序)
5. [服务与开机启动](#5-服务与开机启动)
6. [相机与 OpenCV 阀门识别](#6-相机与-opencv-阀门识别)
7. [机械臂示教、微调与记录位置](#7-机械臂示教微调与记录位置)
8. [底盘站立、坐下与方向控制](#8-底盘站立坐下与方向控制)
9. [HM 阀门电机](#9-hm-阀门电机)
10. [地图、点位和阀门任务](#10-地图点位和阀门任务)
11. [ROS 与 HTTP 接口速查](#11-ros-与-http-接口速查)
12. [源码更新、编译与回退](#12-源码更新编译与回退)
13. [数据与配置备份](#13-数据与配置备份)
14. [故障排查](#14-故障排查)
15. [验收与已知限制](#15-验收与已知限制)

## 1. 项目组成与数据流

项目由四足底盘、Jetson、Nero 七轴机械臂、DaBai DC1 深度相机及独立 HM 电机组成。Windows 电脑用于浏览器操作、SSH 维护及保存记录。

```mermaid
flowchart LR
    PC[电脑浏览器] --> WEB[Jetson 网页服务 8082]
    CAMERA[DaBai DC1] --> ROSCAM[Orbbec ROS 相机驱动]
    ROSCAM --> CV[OpenCV 阀门检测与深度 XYZ]
    CV --> WEB
    WEB --> PLAN[MoveIt 规划 / Servo]
    PLAN --> DRIVER[Nero 驱动 can0]
    DRIVER --> ARM[Nero 机械臂]
    WEB --> NAV[hrsnav HTTP / WebSocket]
    NAV --> CHASSIS[底盘 192.168.123.100]
    WEB --> HM[独立 HM 服务 127.0.0.1:8094]
    HM --> MOTOR[PCAN can2 阀门电机]
```

职责划分：

| 模块 | 职责 |
|---|---|
| Jetson 网页 | 页面、会话、状态显示、任务组织、请求转发 |
| ROS 相机与检测 | 图像、深度、候选阀门、稳定 XYZ |
| MoveIt / Servo | 机械臂路径、关节限位、模型碰撞与轨迹 |
| Nero 驱动 | CAN 通信、使能、示教切换、真实关节反馈 |
| hrsnav | Jetson 与底盘之间的通信；导航和底盘动作在底盘执行 |
| HM 独立服务 | 电机连接、反馈、运行任务及保护停止 |

“接口接受请求”“规划成功”“驱动收到命令”和“实物到位”是不同阶段。验收时应同时查看真实反馈和现场动作。

## 2. 地址与页面入口

| 用途 | 当前地址 |
|---|---|
| Jetson SSH | `dog@192.168.10.45` |
| 机器狗移动操作 | <http://192.168.10.45:8082/dog-ops> |
| 相机与机械臂工作台 | <http://192.168.10.45:8082/studio> |
| HM 电机调试 | <http://192.168.10.45:8082/hm-motor> |
| Jetson 网络设置 | <http://192.168.10.45:8082/network> |
| 机械臂实时按键通道 | `ws://192.168.10.45:8083/control` |
| 蒲公英 Jetson 虚拟地址 | `172.16.0.202` |
| 底盘 API | `http://192.168.123.100:8888/api/nav` |
| 底盘实时 ROS 通道 | `ws://192.168.123.100:8888/api/rt` |

访问 `/` 当前会跳转到 `/dog-ops`。需要看机械臂位置卡片，应直接打开 `/studio`。

Jetson 的 `wlan0` 使用 `192.168.10.45/24`；`eth0` 当前包含 `192.168.123.99/24` 和 `10.21.20.99/24`。其中 `192.168.123.99/24` 用于直达底盘网段。

### SSH 与网页连通性

Windows PowerShell：

```powershell
ssh dog@192.168.10.45
curl.exe -I --connect-timeout 5 http://192.168.10.45:8082/studio
```

网页处理器未必实现 HEAD；若 `curl -I` 返回 501，改用 GET 验证：

```powershell
curl.exe -s -o NUL -w "HTTP %{http_code}\n" http://192.168.10.45:8082/studio
```

### 蒲公英组网

当前组网名为“机器人控制”，Jetson 设备名为“AGX机械臂”。电脑和 Jetson 都在线且处于同一组网时，可将网页地址中的 `192.168.10.45` 替换为 `172.16.0.202`。

在 Jetson 查询或交互登录：

```bash
systemctl status pgyvpn.service --no-pager
/usr/sbin/pgyvisitor showsets
/usr/sbin/pgyvisitor getmbrs -m
/usr/sbin/pgyvisitor login
```

账号、密码通过交互输入，不放入教程、脚本、Git 或命令历史。虚拟地址连接失败不代表局域网连接也失败；先分别测试两个地址。

## 3. 目录与功能包

### Windows 工程

根目录：`D:\deskpo\小狗开阀门`。

| 目录 | 用途 |
|---|---|
| `agx_arm_ros_stage/` | ROS 工程、本地修改与多次远端合入的暂存目录 |
| `hrsnav/` | 底盘 API 文档、SDK 和通信示例 |
| `nero_autostart/` | 早期启动脚本的本地副本；真实启动以远端服务为准 |
| `nero_tcp_gui/` | 旧版 Windows SSH 末端控制界面 |
| `nero_web/` | 旧版本机 Web 控制台，默认 `127.0.0.1:8765` |
| `nero_gripper_moveit_config/` | 另一个机械臂 MoveIt 配置目录，不能直接替换当前运行配置 |
| `records/` | 带时间的关节角、测试及现场记录 |
| `deployment/`、`.photo_feature_stage/` 等 | 专项部署补丁、合入副本；不是完整统一的发行版本 |

### Jetson 工程

```text
/home/dog/agx_arm_ws/
├── src/
│   ├── agx_arm_ros/src/
│   │   ├── agx_arm_ctrl/         # Nero ROS 驱动
│   │   ├── agx_arm_description/  # URDF / Xacro / 网格
│   │   ├── agx_arm_moveit/       # MoveIt、控制器与规划启动
│   │   ├── agx_arm_msgs/         # 自定义消息
│   │   ├── valve_detector/      # 视觉、Web、机械臂及底盘组织逻辑
│   │   └── hm_motor_control/    # 独立阀门电机功能包
│   ├── OrbbecSDK_ROS2/          # 当前相机驱动
│   └── hrsnav/                  # 底盘通信 SDK、API 文档
├── install/                    # 当前实际运行的安装产物
├── build/
├── log/
├── boot/                       # systemd 调用的 run-*.sh
├── records/                    # Jetson 现场记录
├── backups/                    # 更新前备份
└── data/web_photos/             # 网页拍照 JPEG 与 JSON
```

另有 `fmindos_sdk` 和历史相机驱动备份等目录，本教程未核定它们在当前工作流中的全部用途，不作为主启动入口。

### `valve_detector` 主要文件

| 文件 | 作用 |
|---|---|
| `web_camera_valve.py` | HTTP/WebSocket 服务、页面和 API 路由 |
| `arm_ui.py`、`web_arm.py` | 机械臂界面与控制状态机 |
| `arm_bridge.py` | 规划、执行、反馈核验与停止 |
| `continuous_jog.py` | 关节连续点动及驱动租约 |
| `saved_pose.py`、`initial_pose.py` | 命名位置与初始位置读取 |
| `planning_boot.py`、`planning_recovery.py` | 从真实关节位置准备规划与恢复 |
| `detector.py`、`valve_detector_node.py` | OpenCV 检测和 ROS 输入输出 |
| `xyz_window.py`、`handeye_coordinates.py` | 稳定 XYZ 和相机到基座坐标转换 |
| `xyz_move.py`、`rpy_control.py`、`motion_speed.py` | 绝对位置、姿态与速度/轨迹检查 |
| `chassis_web.py`、`chassis_direction.py` | 底盘接口、站立坐下及方向控制 |
| `dog_ops_*.py`、`point_valve_task.py`、`valve_workflow.py` | 点位、任务队列、阀门流程 |
| `hm_motor_web.py`、`handle_motor_pair.py` | HM 页面代理与按把手位置联动 |
| `photo_store.py`、`photo_ui.py` | 照片保存及查看 |
| `boot_home.py`、`boot_voice.py` | 开机回位状态与播报 |

## 4. 日常开机与操作顺序

1. 检查机械臂、相机、底盘及 HM 电机供电和连接，给开机回位预留空间。
2. 电脑连接设备局域网或蒲公英，打开 `/dog-ops`。
3. 查看本次开机回位状态、机械臂报警及底盘连接。未完成回位核验时，部分操作会被锁定。
4. 需要调试机械臂和相机时打开 `/studio`，确认图像刷新、关节反馈在线。
5. 使用“一键启动 · 准备执行”完成页面要求的模式恢复、使能和规划对齐。
6. 在操作区域空旷的条件下选择预览、微调或记录位置返回；结束后核对真实反馈。
7. 操作底盘前让机械臂处于适合移动的姿态，退出示教并停稳；需要坐下时先停止导航和运行任务。
8. 使用独立阀门电机时进入 `/hm-motor`，按第 9 节准备。

**开机并不等于设备不会动作。** 当前系统包含开机机械臂对齐/回位逻辑，其启用状态与配置有关。不要在有人扶动、接触设备时通过整机重启进行试错。

## 5. 服务与开机启动

### ROS 环境

以下 ROS 命令在 Jetson 的 Bash 执行：

```bash
source /opt/ros/humble/setup.bash
source /home/dog/agx_arm_ws/install/setup.bash
export ROS_DOMAIN_ID=0
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
```

不要将上述 Bash 命令直接粘贴到 Windows PowerShell。先 SSH 登录 Jetson。

### 服务分工

| 服务 | 范围 | 作用 |
|---|---|---|
| `agx-studio.target` | 用户 | 组织六个 AGX 服务，当前 enabled |
| `agx-web.service` | 用户 | Web 8082 和实时控制 8083 |
| `agx-camera.service` | 用户 | DaBai DC1 相机 |
| `agx-valve-detector.service` | 用户 | OpenCV 检测 |
| `agx-arm-driver.service` | 用户 | Nero 真机驱动，can0 |
| `agx-arm-planning.service` | 用户 | 实测起点准备与 MoveIt |
| `agx-arm-servo.service` | 用户 | 连续点动 Servo |
| `hm-motor.service` | 用户 | HM 电机服务，本机 8094 |
| `hm-can-routing.service` | 系统 | 按已确认的硬件给 CAN 接口命名 |
| `hm-can1.service` | 系统 | 名字保留旧名称，实际准备 **can2** |
| `nero-initial-position.service` | 系统 | 开机对齐；当前覆盖配置调用 `boot_alignment.py` |
| `pgyvpn.service` | 系统 | 蒲公英组网 |

用户服务在 `dog` 账号下用 `systemctl --user`；系统服务不用 `--user`。当前 `dog` 已启用 `Linger=yes`，不依赖 SSH 会话保持运行。

日常只读检查：

```bash
systemctl --user status agx-web.service agx-arm-driver.service --no-pager
systemctl --user status agx-camera.service agx-valve-detector.service --no-pager
systemctl --user status agx-arm-planning.service agx-arm-servo.service hm-motor.service --no-pager
systemctl cat nero-initial-position.service
systemctl status hm-can-routing.service hm-can1.service --no-pager
loginctl show-user dog -p Linger
journalctl --user -u agx-web.service -n 80 --no-pager
journalctl --user -u agx-arm-driver.service -n 80 --no-pager
```

确认没有运行中的动作或任务后，才进行单项重启，例如：

```bash
systemctl --user restart agx-web.service
```

Web 重启会使控制会话失效；底盘登录可能需要重新建立，不会把正在运行的操作当作已完成。相机独立排障可重启相机服务。不要用重启驱动或开机回位服务代替运动停止按钮。

现机已有自启动配置，不需要反复 enable。新部署恢复自启动时，在完成配置核对后使用：

```bash
sudo loginctl enable-linger dog
systemctl --user enable agx-studio.target hm-motor.service
```

以上 `enable` 只配置下次启动，不包含 `--now`。首次整套启动可能进入回位流程，应按现场开机步骤操作。

## 6. 相机与 OpenCV 阀门识别

当前相机参数来自 `boot/run-camera.sh`：

| 项目 | 当前配置 |
|---|---|
| 型号 / 序列号 | DaBai DC1 / `CC1N16203VW` |
| product_id | `0x0657` |
| 启动文件 | `orbbec_camera ob_camera.launch.py` |
| 彩色 | 640×480，30 FPS，MJPG |
| 深度 | 640×400，30 FPS，Y11 |
| IR | 关闭 |
| 点云 / 彩色点云 | 配置为开启；是否实际发布需看实时话题 |

当前 OpenCV 配置为圆半径 35～160 px、最低评分 0.65、最多保留 1 个候选。它是圆周边缘/轮廓检测，不是已训练好的通用阀门语义模型；更换距离、光照、背景后需要实测调整。

检查图像与识别：

```bash
ros2 topic list -t
ros2 topic hz /camera/color/image_raw
ros2 topic hz /camera/depth/image_raw
ros2 topic echo /valve_detector/detections_json --once
ros2 service call /valve_detector/get_xyz_3s std_srvs/srv/Trigger '{}'
```

`topic hz` 会持续运行，检查几秒后按 Ctrl+C 退出。

稳定 XYZ 服务取最近 3 秒样本中评分最高的 20%，要求至少 10 个有效样本、最新样本不超过 0.5 秒、目标像素跨度不超过 25 px。机械臂或目标刚移动时，先保持静止再取值。

### 坐标系与手眼转换

- 检测器的原始 XYZ 属于相机坐标系。
- 机械臂 TCP 与相机 XYZ 不能直接相减后作为运动目标。
- 当前 `handeye_coordinates.py` 使用 `eye_in_hand_2026-09-18` 外参、实测关节 FK 和相机光学 TF，并叠加基座平移修正。
- 修正文件是 `/home/dog/.config/agx-studio/handeye-correction.json`。这是当前装配配置，不是任意相机/夹具都能复用的标定结果。
- 安装位置、夹具或相机变化后，需要重新校验；“能显示坐标”不证明抓取点已经准确。

此前临时使用过用户给定的 70 mm 尖端偏移，它不是全项目通用、已标定的 TCP 定义。使用时必须明确起点和方向。

### 网页拍照

`/studio` 支持保存标注图，文件位于 `/home/dog/agx_arm_ws/data/web_photos`，包含 JPEG 和 JSON 元数据。画面过期时会拒绝保存；照片不是运动验证结果。

## 7. 机械臂示教、微调与记录位置

### 准备执行

在 `/studio` 查看反馈、故障码和当前模式，点击“一键启动 · 准备执行”。它会组织驱动、退出示教、使能及规划对齐。等“执行就绪”后再发起目标运动。

当前驱动脚本使用 Nero、`fw_version:=v120`、`can_port:=can0`、`auto_enable:=false`、`control_enabled:=false`；`speed_percent:=100` 是底层配置，不代表网页目标可以超越模型的速度、加速度和关节限位。

### 拖动示教

1. 托住机械臂，点击进入拖动示教。
2. 缓慢摆到所需姿态，停稳后记录。
3. 点击“退出示教 · 切回普通控制”或页面对应的退出按钮。
4. 等正常关节反馈和 TCP 恢复，再等待规划起点与真机对齐。

示教期间可能主要出现 `/feedback/leader_joint_states`，正常 `/feedback/joint_states` 和 TCP 不更新。当前退出实现使用新鲜示教反馈检查停稳，再调用 SDK 普通控制模式恢复反馈，不使用会关闭常规反馈的从臂模式。

### 微调与速度

- 末端 XYZ / 旋转：按住按钮持续分段规划，松开、移出或窗口失焦时请求停止。
- 关节 ±：当前运行版使用 Servo 连续关节点动。
- XYZ 绝对目标：以 mm 输入，保持或按界面指定姿态规划；先看预览，再执行。
- 输入速度是请求值，实际轨迹受模型速度/加速度、几何连续性、碰撞及反馈条件限制。
- 当前版本的 `motion_speed.py` 验证正有限数；不要把早期 README 的固定 1～10 mm/s、50 mm 单次范围当成所有新界面的统一限制。以当前入口校验和实时提示为准。

### 当前保存的位置

单位均为度，顺序 J1～J7。实际执行保留记录文件中的完整弧度精度。

| 位置 | J1 | J2 | J3 | J4 | J5 | J6 | J7 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 阀门识别位置 | -73.932 | -96.051 | 6.785 | 69.631 | 72.940 | 30.094 | 87.938 |
| 旋转阀门的位置 | -73.932 | -96.051 | 6.785 | 69.631 | 72.940 | 30.094 | 87.938 |
| 按把手：水平 | 3.675 | 25.447 | 1.118 | 91.529 | -0.028 | -1.541 | -35.517 |
| 按把手：垂直 | 8.858 | 18.709 | -1.902 | 56.567 | -1.976 | -8.456 | 93.528 |

当前识别位置与旋转位置确实使用同一组角度。初始位置由 `/home/dog/nero_autostart/initial_position.json` 读取，独立于这些卡片。

**垂直按把手位置目前不可执行：** J7 93.528° 超出当前 URDF 与 SDK 的 ±90°。此前 4 次保持末端位姿的 IK 尝试没有找到可用解；这不证明所有姿态和路径都不可达，但不能据此解锁该记录。应重新示教限位内的位置，或取得对应型号的厂家限位依据后统一核对驱动、模型与配置。

### 如何记录与替换

只读查看：

```bash
ros2 topic echo /feedback/joint_states --once
# 示教模式下，改查：
ros2 topic echo /feedback/leader_joint_states --once
```

记录必须包含名称、时间、反馈话题、消息时间戳、七关节名称、完整弧度值及度数。不能用 MoveIt 的计划关节状态替代真机反馈。数据过期或不完整时不要记录为“当前位置”。

现有本地记录在 `records/`，远端在 `/home/dog/agx_arm_ws/records/`。单独保存 JSON 不会自动改变网页目标；替换卡片时还需要同步 `saved_pose.py` 的目标和 `arm_ui.py` 的展示，并核对两者完全一致。新按把手卡片从后端位置定义生成显示数据。

## 8. 底盘站立、坐下与方向控制

### 使用顺序

1. 在 `/dog-ops` 登录底盘。
2. 停止导航及当前任务。
3. 点击“站立”，确认实物站稳。
4. 在 `/studio` 的“底盘方向控制”设置速度，再按住方向键。
5. 松开按钮停止；使用“坐下”前先结束方向控制、导航和运行任务。

站立、坐下调用底盘中仅包含 `robot_stand` / `robot_crouch` 的独立任务。若底盘缺少对应任务，网页会自动创建对应的单步任务。两个速度输入框不控制站立和坐下的动作速度。

### 当前方向控制参数

| 参数 | 设置 |
|---|---|
| 平移速度 | **0.2～0.8 m/s**，默认 0.2 |
| 转向速度 | 0.05～0.40 rad/s，默认 0.2 |
| 按键行为 | 按住移动，松开、移出或窗口切换时停止 |
| 单次最长按住 | 15 秒 |

0.2 m/s 下限来自现场反馈“低于 0.2 无法移动”。它不是对任意负载、地面条件的保证。开始调试时使用最小有效速度。

当前链路：网页 → Jetson `chassis_direction.py` → 底盘 `/api/rt` 发布 `/cmd_vel` → `joy_cmd_mux` → `/cmd_vel_raw` → `base_driver_bpx`。

页面会记录发送帧数、底盘输出速度和停止原因。没有非零输出时请求停止。底盘原有急停与速度转发节点仍在链路中，不直接向驱动旁路发送运动。

历史 `ws/cmd-joy` 业务接口的响应只说明收到消息，不能当作底盘已移动。当前零速度转发和模拟松开停止已经验证，非零速度的现场效果仍需操作员确认。

## 9. HM 阀门电机

HM 电机独立使用 **can2**，机械臂使用 **can0**。`hm-can1.service` 虽然名字带 can1，实际准备的是 PCAN 通道 B 对应的 can2，不要仅按服务名字改接线。

当前电机 ID 默认为 1、反馈主机 ID 为 0，CAN 比特率 1 Mbps。程序会核验 PCAN 硬件通道，避免 USB 枚举变化后误用机械臂总线。

操作顺序：

1. 打开 `/hm-motor`，连接并读取状态、寄存器。
2. 检查电机 ID、反馈、故障和温度；确认实际转动空间。
3. 手动使能。
4. 设置方向、rpm、时间/圈数/阀门模式、停止扭矩及 Kd。
5. 执行并观察实际圈数、实测速度、峰值扭矩和停止原因。
6. 完成或异常后核对实物状态。

任务支持按时间、实际反馈圈数或阀门条件结束。正转、反转是协议方向，不自动等于开阀、关阀。扭矩阈值是反馈判停，不能视为硬件扭矩钳位。停止使用待机命令并释放力矩，不保证保持位置。

当页面提供“按把手位置绑定参数”功能时，它会检查机械臂是否在水平按把手目标附近（当前最大关节误差阈值 0.2°），且正常反馈、执行状态满足要求。参数加载和真正执行是不同操作；只有显式执行请求才启动电机。

只读检查：

```bash
systemctl --user status hm-motor.service --no-pager
curl -s http://127.0.0.1:8094/status
ros2 topic echo /hm_motor/status --once
ip -details -statistics link show can2
```

需要停止电机时，ROS 提供 `/hm_motor/stop`（`std_srvs/srv/Trigger`）。这属于控制命令，不应放进周期性的只读健康检查脚本。

## 10. 地图、点位和阀门任务

`/dog-ops` 负责地图、路点、任务和顺序执行队列。Jetson 调用 hrsnav；底盘负责实际导航和任务执行。

推荐先验收单个点位，再使用队列：

1. 登录，选择地图及工作点。
2. 站立并启动需要的定位/导航，核对实际站姿、位置及朝向。
3. 配置本点动作，例如相机、识别位、阀门作业及回收机械臂。
4. 准备单个任务并按页面要求确认定位。
5. 观察导航、到达、机械臂动作、回收等各阶段反馈。
6. 单点通过后再组合队列；下一点前应满足机械臂收纳条件。

网页地图显示和 SLAM 位姿不是同一个概念。地图能加载但实时位姿过期时，不应确认“已定位”。PCD 俯视图也不等同于现场完整可通行地图。

阀门流程同时涉及相机外参、抓取几何、接触方向、机械臂限位和负载。实现了按钮或状态机，不表示整套自动开阀已在所有点位完成实物验证。

## 11. ROS 与 HTTP 接口速查

### ROS 只读话题与规划接口

| 接口 | 类型 / 用途 |
|---|---|
| `/camera/color/image_raw` | `sensor_msgs/msg/Image`，彩色图 |
| `/camera/depth/image_raw` | `sensor_msgs/msg/Image`，深度图 |
| `/camera/depth/camera_info` | 深度相机内参 |
| `/valve_detector/detections_json` | JSON 字符串检测结果 |
| `/valve_detector/image_annotated` | 标注图 |
| `/valve_detector/get_xyz_3s` | Trigger，只读稳定 XYZ |
| `/feedback/joint_states` | 正常真机关节反馈 |
| `/feedback/leader_joint_states` | 示教关节反馈 |
| `/feedback/tcp_pose` | TCP 位姿 |
| `/feedback/arm_status` | 控制模式与故障 |
| `/control/joint_states` | 规划/控制侧关节状态，不等于真机状态 |
| `/compute_fk`、`/compute_ik` | 运动学计算，不执行运动 |
| `/compute_cartesian_path`、`/plan_kinematic_path` | 路径规划接口，实际名称以 service list 为准 |
| `/hm_motor/status` | 独立电机状态 |

### HTTP

| 地址 | 说明 |
|---|---|
| `GET /api/status` | 相机及检测等状态 |
| `GET /api/arm/status` | 机械臂状态、反馈、位置操作进度 |
| `GET /api/arm/model` | 当前 URDF 模型描述 |
| `GET /api/chassis/state` | 底盘连接、导航、急停和定位 |
| `GET /api/chassis/direction` | 方向控制状态及速度输出记录 |
| `GET /api/valve/xyz_3s` | 稳定 XYZ |
| `GET /api/valve/calibration` | 坐标/标定相关状态 |
| `GET /api/hm-motor/status` | HM 状态代理 |
| `GET /api/hm-motor/handle-profile` | 按把手配对状态 |
| `GET /api/photos` | 照片列表 |
| `POST /api/photos/capture` | 保存图像，不执行运动 |

运动类 POST 包括 `/api/arm`、`/api/chassis/command`、`/api/chassis/direction` 和 `/api/hm-motor/command`。它们需要会话、心跳、就绪和互斥条件；不要用只发一次请求的简单脚本替代完整网页控制流程。

## 12. 源码更新、编译与回退

### 先确认当前真正运行的文件

本项目经历过多次定点部署。Windows 的 `agx_arm_ros_stage/src`、专项暂存目录、远端 `src` 和 `install` **可能不是同一版本**。某些新增包仅在远端完整存在。

```bash
source /opt/ros/humble/setup.bash
source /home/dog/agx_arm_ws/install/setup.bash
python3 -c "import valve_detector.web_camera_valve as m; print(m.__file__)"
ros2 pkg prefix valve_detector
systemctl --user cat agx-web.service
```

不要从旧本地目录整包覆盖远端。修改前比较当前运行文件和源码；把最新已验收的改动合入源码，保证下一次编译不会丢失照片、位置卡片、方向控制或其他新功能。

### 已有设备上的标准更新流程

1. 记录版本和要修改的文件，确认没有运行中的机械臂、底盘或电机任务。
2. 备份相关源码、安装产物和配置，保留原始位置记录。
3. 在最新源码上修改；运行与变更有关的测试、语法及目标一致性检查。
4. 构建受影响包；不要无差别重新安装全部依赖。
5. 重启受影响服务，检查 HTTP、ROS 反馈和日志。
6. 只有运动功能确有变化时，再安排现场低速验收。

在源码已同步为当前版本后，构建示例：

```bash
cd /home/dog/agx_arm_ws
source /opt/ros/humble/setup.bash
source install/setup.bash
colcon build --packages-select valve_detector
source install/setup.bash
```

驱动改动使用 `--packages-select agx_arm_ctrl`；HM 改动使用 `--packages-select hm_motor_control`；模型和规划改动涉及 `agx_arm_description`、`agx_arm_moveit`。修改 URDF 后，仅刷新浏览器不足以重载 MoveIt 里的模型。

### 新机器部署准备

本教程不是一键可复现镜像：应先准备匹配 Jetson 的 Ubuntu/ROS 2 Humble、Python 3、编译工具、Orbbec SDK、pyAgxArm、MoveIt/Servo、OpenCV 和 hrsnav 依赖，并取得本项目当前完整源码及硬件资料。

依赖以各包 `package.xml`、`setup.py` 和原项目 README 为准。安装 ROS 基础环境后，可在准备好的工作空间使用：

```bash
rosdep install --from-paths src --ignore-src -r -y --rosdistro humble
```

该命令会安装依赖，应只在部署维护窗口执行。完成编译后再配置网络、CAN 硬件映射、相机串号、启动脚本和 systemd。不要把当前设备的零点、限位、外参、记录姿态直接作为另一台设备的有效标定。

### 备份与回退

远端已有 `/home/dog/agx_arm_ws/backups/` 下的时间目录。发生回归时先定位哪个更新引入问题，选用同一批次的匹配文件回退，避免只恢复前端而保留不兼容后端。

停止受影响任务后，恢复该批次对应的源码和安装文件，再重启对应服务。不要使用删除整个工作空间或强制清空源码的方式回退。

## 13. 数据与配置备份

| 数据 | 位置 |
|---|---|
| 本地关节记录 | `D:\deskpo\小狗开阀门\records` |
| 远端关节和现场记录 | `/home/dog/agx_arm_ws/records` |
| 更新前备份 | `/home/dog/agx_arm_ws/backups` |
| 初始机械臂位置 | `/home/dog/nero_autostart/initial_position.json` |
| 开机回位配置 / 状态 | `/home/dog/.config/agx-studio/boot-home.json`、`boot-home-state.json` |
| 底盘工作点与任务 | `/home/dog/.config/agx-studio/dog-ops.json` |
| 阀门示教工作流 | `/home/dog/.config/agx-studio/valve-workflows.json` |
| 手眼平移修正 | `/home/dog/.config/agx-studio/handeye-correction.json` |
| 照片 | `/home/dog/agx_arm_ws/data/web_photos` |
| 系统启动定义 | `/etc/systemd/system/` 中对应服务及其 drop-in |
| 用户服务 | `/home/dog/.config/systemd/user/` |

部分配置（例如开机底盘连接配置）可能包含凭据。备份应按敏感文件管理，分享教程或报错日志时不要附上密码、Token 或完整配置目录。本文不保存任何登录密码。

关节记录中弧度是精确数据，界面度数通常保留三位小数。备份和替换时以 `joint_names` 对应 `joint_rad`，不要依靠字典显示顺序猜测关节。

## 14. 故障排查

| 现象 | 优先检查 | 处理方向 |
|---|---|---|
| 网页打不开 | LAN ping、SSH、8082、`agx-web.service` | 区分网络断联和 Web 服务异常 |
| 蒲公英地址不通，LAN 正常 | 两端组网登录、电脑虚拟网卡 | 恢复组网，不先重启机械臂 |
| 按钮灰色 | 反馈新鲜度、示教、执行就绪、限位、其他任务 | 阅读按钮附近原因，不只看“服务 active” |
| “关节反馈未就绪” | 正常与 leader 两种关节话题 | 示教退出后确认正常反馈恢复 |
| “MoveIt 与真机不一致” | `/control/joint_states` 与真实反馈 | 按真机位置重新对齐规划，不能用旧轨迹强行执行 |
| “超出模型限位” | 记录角度、URDF、SDK、零点 | 核对配置；不只解除网页 disabled |
| “页面心跳中断” | 页面后台、网络抖动、服务重启 | 恢复连接并重新发起，动作不会自动续跑 |
| 底盘不移动 | 登录、站立、导航任务、急停、速度、输入/输出 | 平移不能低于 0.2；检查方向控制报告 |
| `/cmd_vel` 有值、`/cmd_vel_raw` 为零 | 底盘转发节点、输入源、急停 | 进一步查底盘，不直接旁路驱动 |
| 相机启动无图 | USB、序列号、相机服务、话题频率 | 当前 USB 配置使用 MJPG/Y11；不要盲目提高分辨率 |
| 有图但无稳定 XYZ | 深度、内参、样本数量、是否刚移动 | 保持静止并等待有效深度样本 |
| HM 页面不可用 | `hm-motor.service`、本机 8094 | 检查独立服务和代理 |
| HM 无反馈 | can2 是否正确 PCAN 通道、供电、ID、比特率 | 保留 can0，不混用两条总线 |
| 开机后操作一直锁定 | 开机回位状态、CAN 路由和底盘可达性 | 排查回位核验条件，不伪造完成标记 |

常用只读命令：

```bash
ip -brief -4 address
ip -details -statistics link show can0
ip -details -statistics link show can2
ros2 node list
ros2 topic list -t
ros2 service list
curl -s http://127.0.0.1:8082/api/arm/status
curl -s http://127.0.0.1:8082/api/chassis/state
curl -s http://127.0.0.1:8082/api/chassis/direction
```

CAN 的 `ERROR-ACTIVE` 是正常可通信状态名，不等于“总线正在报错”；应结合 bus-off、错误计数、丢包趋势和实际接收帧判断。

## 15. 验收与已知限制

| 层级 | 通过标准 |
|---|---|
| 服务 | 进程可运行、页面可访问、无导入或启动异常 |
| 数据 | 图像和真机反馈持续更新，时间戳新鲜 |
| 目标 | 页面角度、保存记录和后台执行目标一致 |
| 规划 | 完整路径通过，起点与真机一致，限位与速度约束有效 |
| 执行 | 动作期间反馈持续、松开/停止生效、实际到位核验通过 |
| 实物作业 | 现场确认站立、行走、接触、转阀、退出和回收都符合预期 |

截至本教程整理时：

- AGX Web、相机、检测、机械臂驱动/规划以及 HM 服务均查询到运行状态；这是当时快照。
- 已保存的水平/垂直按把手位置和网页功能已部署；垂直位置仍因 J7 超限不能执行。
- 底盘平移范围已改为 0.2～0.8 m/s；零速度传递和离线停止逻辑有验证记录，不能据此宣称当前非零实物运动已验收。
- 机械臂模型可视化不等于完整环境碰撞地图，视觉外参和末端接触位置仍需现场核对。
- 历史 README 中的部分固定速度范围、距离限制、页面锚点和运行路径已过时。本教程遇到与现机冲突时，应重新读取现机代码、有效服务配置和硬件资料。

相关原始资料：

- [ROS 驱动 README](agx_arm_ros_stage/README.md)
- [MoveIt README](agx_arm_ros_stage/src/agx_arm_moveit/README.md)
- [valve_detector README](agx_arm_ros_stage/src/valve_detector/README.md)
- [hrsnav WebSocket API](hrsnav/api/WS_API.md)
- [底盘通信交接文档](Jetson与底盘通信交接.md)
- [旧版 Windows TCP GUI](nero_tcp_gui/README.md)
- [旧版本机 Web 控制台](nero_web/README.md)

维护原则：保留原始反馈、记录修改前版本、分清源码与运行产物、每次部署后验证实际入口，并把软件验证与实物验证分别记录。
