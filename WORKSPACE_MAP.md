# agx_arm_ws 工作空间目录说明

工作空间路径：`/home/dog/agx_arm_ws`（ROS 2 Humble）

| 目录 | 用途 |
| --- | --- |
| `src/agx_arm_ros/src/` | 机械臂、MoveIt、消息接口、阀门检测的源码包 |
| `src/OrbbecSDK_ROS2/` | 奥比中光相机 ROS 2 驱动源码 |
| `src/hrsnav/` | 导航 SDK；`colcon list` 显示其中的 `nav-sdk` Python 包 |
| `src/OrbbecSDK_ROS2-v2-main-backup-20260928-205632/` | 旧版相机驱动备份；已有 `COLCON_IGNORE`，构建时会跳过 |
| `build/` | colcon 编译过程文件 |
| `install/` | colcon 安装结果；启动脚本会加载 `install/setup.bash` |
| `log/` | colcon 构建日志（`latest` 指向最近一次构建） |
| `Log/` | 相机 SDK 运行日志，与 `log/` 用途不同 |
| `boot/` | 实际使用的启动脚本：机械臂驱动、规划、相机、阀门检测和 Web |
| `boot-stage/` | systemd 服务/target 文件及对应的脚本副本 |
| `records/` | 阀门识别位置等运行记录 |

## 当前 ROS 包

- 机械臂：`agx_arm_ctrl`、`agx_arm_description`、`agx_arm_moveit`、`agx_arm_msgs`
- 视觉：`orbbec_camera`、`orbbec_camera_msgs`、`orbbec_description`、`valve_detector`
- 其他：`nav-sdk`

## 维护提示

- `boot-stage/*.service` 的 `ExecStart` 使用 `/home/dog/agx_arm_ws/boot/` 下的脚本；调整 `boot/` 路径前应同步服务配置。
- `src/` 内的相机驱动备份已有 `COLCON_IGNORE`；保留该标记可避免重复包名参与构建。
- `src/agx_arm_ros/.git` 仅有部分 Git 元数据，当前不能执行 `git status`。如需版本管理，应核实原仓库后再修复。
- `build/`、`install/`、`log/` 属于构建产物；`records/` 和 `Log/` 含运行数据。
