> 当前运行目录：`/home/dog/agx_arm_accept_20261020`。
> 当前维护分支：`refactor/arm-control-decoupling-20261113`，仓库：`kian0711/agx-valve-robot`。
> 2026-11-13 已完成代码备份、活动 Git 版本库恢复和机械臂控制职责拆分。
> 当前模块、验证范围及部署回退说明见 [机械臂控制模块记录](docs/ARM_CONTROL_MODULES_20261113.md)。
> 以下 Phase 说明保留为历史记录，其“未部署”和旧工作区路径不能用于判断当前实机版本。

# agx_arm_ws 工作空间目录说明

运行仓库：`/home/dog/agx_arm_ws`，分支 `main`。开发工作树：
`/home/dog/agx_arm_ws_productize`，分支 `productize`。当前未部署开发分支。

| 目录 | 用途 |
| --- | --- |
| `src/agx_arm_ros/src/` | 机械臂、HM、MoveIt、消息接口、阀门检测及 Web 源码 |
| `src/OrbbecSDK_ROS2/` | 奥比中光相机 ROS 2 驱动源码 |
| `src/hrsnav/` | 导航 SDK 与现场辅助脚本 |
| `deploy/boot/` | 唯一维护的启动脚本；`env.sh` 统一公共环境和模式查询 |
| `deploy/systemd/user/` | 以实际 user unit 为基准的服务配置及 drop-in |
| `deploy/systemd/system/` | Phase 0 保存的系统单元快照，本轮不安装 |
| `deploy/config/` | production 模板、速度限值和站点配置；经构建安装为只读配置来源 |
| `deploy/install.sh` | 用户手动执行的文件安装入口；不自动操作服务 |
| `boot/` | productize 中仅保留兼容转发脚本；main 仍保留原运行脚本 |
| `deployment-archive/` | 将来手工安装时保存被覆盖配置与 MANIFEST；不纳入 Git |
| `build/`、`install/`、`log/` | 正式构建产物，本轮不改；候选构建仅使用各阶段 `/tmp/agx_phase2_*` 至 `/tmp/agx_phase9_*` |
| `records/`、`Log/` | 现场记录与相机运行数据，不纳入 Git |

## 归档和配置

- `boot-stage/` 已从 productize 移到 `/home/dog/agx_arm_archive/2026-10-19/phase2/boot-stage/`；运行 main 的副本不动。
- Phase 2 归档清单：`/home/dog/agx_arm_archive/2026-10-19/phase2/MANIFEST.jsonl`。
- 历史备份与不完整嵌套 Git 元数据已在 Phase 0 归档，见 `docs/phase0-20261019.md`。
- 实机私密配置在 `~/.config/agx-studio/`，本轮不创建、不覆盖。
- HM 直接执行安装后的 `install/hm_motor_control/lib/hm_motor_control/hm_motor_node`；HM deploy 辅助资源已在 Phase 3 安装到 share/hm_motor_control/deploy；仅作为资源，不会自动启用。
- `servo_guard`、URDF 和模型限速保持独立。任何新单元的生效和实机运动验收均由用户后续手动完成。

- 路径统一入口：agx_studio_common/paths.py；站点源：deploy/config/site.yaml；手眼标定：valve_perception/config/handeye_eye_in_hand.yaml。
- Phase 3/4/5 记录分别见 docs/phase3-20261019.md、docs/phase4-20261019.md、docs/phase5-20261019.md；代码尚未部署或真机验收。

## Phase 7 包边界（productize，未部署）

| 包 | 职责 |
| --- | --- |
| agx_studio_common | 模式、路径、凭据、日志/审计、速度/站点配置及只读开机门禁 |
| valve_perception | 检测、相机坐标、评分窗口与手眼标定 |
| agx_arm_bridge | 机械臂桥接、点动、姿态/几何/限位及规划启动 |
| agx_chassis_bridge | 底盘状态、定位与方向适配 |
| agx_task_workflow | 作业、开机回位、HM配对及systemd oneshot worker |
| agx_studio_web | HTTP/WebSocket宿主、WebArm、页面与主要静态资源 |
| valve_detector | 原入口、模块及launch/config资源的兼容层 |

限值/模式模板/站点配置仍以deploy/config为源码，安装到agx_studio_common的share/config。
静态片段以data_files安装；认证脚本随common、方向片段随chassis，其余随web。
兼容入口valve_detector、valve_web、planning_boot、agx-mode、agx-oneshot保留；未更新或启用真实unit。
详见docs/phase6-20261019.md和docs/phase7-20261019.md。

## Phase 8 官方驱动补丁（未部署）

patches/agx_arm_ctrl/记录固定上游、4份补丁和URDF差异；守护实现仍在agx_arm_ctrl，未移动或修改逻辑。
本地bare fork位于/home/dog/agx_arm_archive/2026-10-19/phase8/agx_arm_ros_fork.git，
维护upstream-ros2与productize-agx-driver两个分支；没有GitHub发布。
URDF是定制部分导出，不能按上游gitlink直接恢复；详见docs/phase8-20261019.md。

## Phase 9 测试与交付

| 路径 | 用途 |
| --- | --- |
| test_support/ | pytest 模式 fixture、硬件/网络/服务动作隔离 |
| ci/ | /tmp 构建测试脚本、覆盖率合并、CI 容器依赖安装 |
| .github/workflows/ros-humble-offline.yml | ros:humble、production/debug 独立矩阵，无发布步骤 |
| docs/modes.md | 模式规则、配置示例、访问和后续手工切换说明 |
| docs/delivery-status.md | 任务书交付物、证据路径和未完成验收 |
| docs/phase9/ | 测试结果、覆盖率与人工硬件签核清单 |

Phase 9 的第四份补丁同步格式修正、pytest 配置和共享隔离插件，不改变运动守护逻辑。
CI 依赖锁使用与现场 236 个源码/类型文件一致的官方历史 SDK 841a625；较新 SDK 和 URDF 的限位差异见 docs/limit-provenance-review.md，不自动同步现场。
任务书在 Phase 9 结束，没有定义 Phase 10；交付收尾不代表部署、main 合并或真机验收通过。
