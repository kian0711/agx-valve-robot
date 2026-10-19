# Jetson 运行版同步状态

日期：2026-10-19。

本仓库当前归档的是 Windows 工程中可用的源码、资源、教程与专项修复副本。上传准备期间，Jetson `192.168.10.45` 的 SSH 曾返回主机名 `nvidia`，但随后持续发生连接/握手超时，因此未能完成完整远端源码拉取。

## 已包含

- 本地 `agx_arm_ros_stage/src` 各 ROS 功能包、模型、配置及已有测试。
- 底盘 hrsnav SDK 与 API 文档。
- Windows 旧版 GUI/Web 控制台。
- `deployment`、点开头的审查暂存目录与 `agx_arm_ros_stage/*_update` 中的历史及近期修复。
- 最近手动执行下一动作的四个代码修复和紧凑界面适配，位于 `agx_arm_ros_stage/manual_next_action_update`。
- 项目教程与关节记录。

## 待核对/补齐

1. `/home/dog/agx_arm_ws/src`，特别是仅在远端存在的 `hm_motor_control`、相机驱动及其他附属包。
2. 当前 `install` 中与源码有差异的运行版 Python 模块。
3. `boot/run-*.sh`、`nero_autostart` 与有效的 systemd 单元及覆盖配置。
4. 配置模板及第三方依赖版本；不得同步设备登录密码、Token 或私钥。

不要直接用本地历史源码整包覆盖真机。完成远端拉取后应保留单独的运行版快照，比较差异、同步完整源码，再更新 `SOURCE_MANIFEST.json` 的核对状态。
