# agx_arm_ws

Jetson 实机工作空间，源目录：`/home/dog/agx_arm_ws`。

本仓库 `main` 按完整 ROS 工作空间组织，包含 `src/` 下各功能包和 SDK、`boot/`、部署服务、工作空间说明和教程。不是单独的 `valve_detector` 包。

## 目录

```text
agx_arm_ws/
├── src/
│   ├── agx_arm_ros/              # 机械臂、模型、MoveIt、阀门识别、HM 电机
│   ├── OrbbecSDK_ROS2/          # 相机驱动和所需厂商 SDK 资源
│   ├── hrsnav/                  # 底盘通信 SDK、API 文档及回位脚本
│   └── fmindos_sdk/             # 实机工作空间附属 SDK
├── boot/                       # 当前服务启动脚本
├── deployment/systemd/          # 有效用户/系统服务与覆盖配置
├── docs/                       # 教程和相关文档
├── WORKSPACE_MAP.md             # 原工作空间说明
├── WORKSPACE_SNAPSHOT.json      # 远端快照文件、模式和 SHA-256
└── UPLOAD_MANIFEST.json         # 来源、运行版差异、脱敏和 ROS 包清单
```

`build/`、`install/`、日志、照片数据、旧备份及缓存可重新生成，不作为源代码上传。厂商 SDK 自带的库属于源目录依赖资源，与工作空间编译输出不同，保留在原位置。

部分部署过的 Python 模块在原始 `src` 与当前 `install` 中不一致。本次上传副本用当前运行版补齐这些模块，路径和原始/运行版哈希记录在清单中；Jetson 原文件未修改。

## 使用文档

- [项目使用与维护教程](docs/项目使用与维护教程.md)
- [原工作空间说明](WORKSPACE_MAP.md)
- 源码中各功能包自己的 README 和许可证。

教程包含部分 Windows 历史工程路径，远端工作空间的实际位置以本 README 和上传清单为准。

## 编译

设备环境为 ROS 2 Humble。先按各功能包要求安装匹配的 pyAgxArm、相机 SDK、MoveIt/Servo 及 Python 依赖，再执行：

```bash
cd /home/dog/agx_arm_ws
source /opt/ros/humble/setup.bash
rosdep install --from-paths src --ignore-src -r -y --rosdistro humble
colcon build
source install/setup.bash
```

已有设备只修改某个包时，可使用 `colcon build --packages-select <包名>`。不要同时启动两套机械臂驱动或手动启动与 systemd 重复的节点。

```bash
export ROS_DOMAIN_ID=0
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
systemctl --user status agx-studio.target agx-web.service --no-pager
```

`boot/` 和 systemd 配置使用实机绝对路径、相机串号、CAN 硬件映射及外部启动文件，迁移到新机器前必须按实际设备调整。仓库不包含设备登录密码、Token、私钥，也不包含 `/home/dog/.config/agx-studio` 的私密运行配置。

## 网页

- `/studio`：相机、机械臂、保存位置、底盘方向控制。
- `/dog-ops`：底盘连接、地图、点位和任务。
- `/hm-motor`：独立 HM 阀门电机。

当前实机地址为 `http://192.168.10.45:8082`，具体配置参见教程。编译和启动配置不是运动验收；执行前需核对现场状态及程序就绪提示。

先前上传的 Windows 本地项目归档保留在分支 `local-project-archive-20261019`，不混入此工作空间根目录。
