# AGX Valve Robot · 小狗开阀门

ROS 2 Humble / Jetson 上的机械臂、相机阀门识别、四足底盘通信与独立阀门电机项目。

## 入口

- [项目使用与维护教程](项目使用与维护教程.md)：部署、启动、网页操作、备份及故障排查。
- [ROS 工程](agx_arm_ros_stage/README.md)：Nero 驱动、模型和 MoveIt 配置。
- [底盘通信交接](Jetson与底盘通信交接.md)：hrsnav API 和网络职责。
- [Web 审查记录](docs/Web逻辑审查与修复_20261018.md)。

网页服务在 Jetson 的 8082 端口：`/studio` 为相机和机械臂，`/dog-ops` 为底盘任务，`/hm-motor` 为独立电机。机械臂使用 can0，独立 HM 电机使用 can2。

## 仓库范围

本仓库保留本地项目源码、模型网格、配置、教程、测试和专项部署补丁。`agx_arm_ros_stage/*_update`、`deployment/`、点开头的暂存目录属于不同时间的修改/部署快照，不应按修改时间盲目叠加到真机。

`nero_web/` 和 `nero_tcp_gui/` 是早期 Windows 控制入口，与 Jetson 上当前 Web 的部署方式不同。

首次代码归档时间为 2026-10-19。远端同步状态和文件校验信息见 [SOURCE_MANIFEST.json](SOURCE_MANIFEST.json)；它明确区分本地归档与是否已核对 Jetson。

## 依赖与构建

请先阅读教程，准备与硬件匹配的 ROS 2 Humble、MoveIt/Servo、Orbbec 驱动、pyAgxArm 和 hrsnav。依赖以相应 `package.xml`、`setup.py`、锁文件和上游项目的许可证为准。

```bash
cd /home/dog/agx_arm_ws
source /opt/ros/humble/setup.bash
colcon build --packages-select valve_detector
source install/setup.bash
```

上述命令仅演示已有完整工作空间的构建；历史暂存源码不保证与当前真机运行版一致。导入包、规划通过或软件测试成功，都不代表实物动作已验收。

## 数据和凭据

- 不包含安装包、PDF/海报输出、node_modules、虚拟环境、编译产物、运行日志和大压缩备份。
- 发现的凭据字面值已在上传副本中移除或改为环境变量输入；原工程保持不变。需要凭据的 Python 示例可通过 `AGX_PASSWORD` 环境变量提供。
- 不上传 `.env`、SSH 私钥、浏览器凭据或设备运行时登录配置。设备零点、硬件限位、标定和记录位置不能直接套用到其他机器。
- 现有第三方许可证保留在原目录。本仓库不对厂商代码另行授权，也不将其统一改为其他许可证。

## 当前限制

垂直按把手记录的 J7 为 93.528°，超过当前模型/SDK 的 ±90°，不会强行解锁；需重新示教或依据厂家资料核对限位。底盘及接触转阀的实际效果仍需逐项现场核验。
