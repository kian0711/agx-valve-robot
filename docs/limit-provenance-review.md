# SDK/URDF 限位来源复核（只读审查）

## 范围

开发分支 productize，审查前提交 c8a809a；目标远端 192.168.10.45。
仅读取磁盘源码、安装元数据和 GitHub 官方历史；不构造机械臂/电机对象，不查询节点或固件状态，不打开 CAN。
本次仅更正 CI 依赖版本与审查文档，现场 SDK、URDF、配置、服务均保持原样。

## SDK 来源证据与更正

此前“现场 SDK 定制限位”的措辞证据不足，应更正为：现场代码与较早的官方版本一致。

1. 已安装 pyAgxArm 版本为 1.0.0；236 个源码/类型文件的 SHA256 均与安装 RECORD 一致。
   这说明文件与当前安装清单相符，不能单独证明安装时间、安装者或 Git 来源。
2. 官方 constants.py 路径历史有 11 个条目；检查前三个版本后，发现现场常量文件与
   [2026-09-04 官方提交](https://github.com/agilexrobotics/pyAgxArm/commit/a13cd89fe17347dcced1f8c1d26ab2ed0c8a0d1b)
   的 Git blob 56ef29a6a9dcb9a0de0f5661470f4272288ecd2e 逐字节一致。
3. 继续比较完整源码：现场 236 个 Python/类型文件与
   [官方提交 841a625](https://github.com/agilexrobotics/pyAgxArm/commit/841a625f5f4920e776f20b934eb13048b747e6d0)
   **全部一致**，没有增加、缺失或不同的源码文件。
   比较范围为 .py/.pyi，排除 .log 标记；不宣称整个安装目录、生成元数据或构建流程相同。
4. Phase 9 初版 CI 固定的 d90e234 同样声明版本 1.0.0，但 constants.py 已不同。
   使用同一个版本号不能证明关节限位一致。

因此 CI 锁改为与现场源码一致的 841a625，归档 SHA256：
`b991aee1c106b787fead92b7d393f8c9ae8629413ba2fcc301ab2186c2335757b`。
旧 CI 的结果和归档保留。新 SDK wheel 仅构建/安装到 /tmp/agx_sdk_baseline_test，用于离线测试。
没有把任何 SDK 安装到实机用户或系统目录。根 requirements.txt 仍保留现场版本记录。

## URDF 来源与一致性

候选源码与 live install 的 nero_description.urdf 逐字节相同，SHA256：
`d2fd1f5b19435d48a46dd64485922d62bdc5c7d09065515c743673bf5405c32a`。
仓库可见的模型历史只有 Phase 0 基线，不能从当前 Git 历史确定更早的修改者或厂家版本。
Phase 8 核实的官方 gitlink 模型与现场仍有差异，原 URDF/网格差异报告继续保留；不自动更新子模块。

## Nero J6 各层限位（rad）

| 层/版本 | 下限 | 上限 | 来源 |
| --- | --- | --- | --- |
| Web JOINT_LIMITS | -0.73 | 0.95 | agx_arm_bridge/arm_bridge.py |
| 候选/正式安装 URDF | -0.73 | 0.95 | nero_description.urdf |
| 现场 SDK / 新 CI 历史基线 | -0.733039 | 0.959932 | 官方 841a625 源码，与现场一致 |
| Phase 9 初版 CI SDK | -0.733039 | 0.872665 | 官方 d90e234 |
| Phase 8 对照的官方 URDF | -0.7330383 | 0.8726646 | 固定 gitlink 的差异记录 |

SDK 新旧版本和现场 URDF 的数值差异仍然存在，但“存在差异”不能证明现场私自改过 SDK。
硬件可允许的真实范围仍需厂家型号/固件依据与现场验收，不能单凭版本新旧决定。

## 候选 Servo 位置守护的推导

候选驱动调用 intersect_position_limits，默认每端向内收缩 0.002 rad：
下限=max(SDK,URDF)+0.002；上限=min(SDK,URDF)-0.002。
只使用默认 Nero 常量与已审计文件计算，不代表读取了正在运行节点的实际参数或固件限位。

| 组合 | J6 下限 | J6 上限 |
| --- | --- | --- |
| 现场/新 CI SDK + 现场 URDF | -0.728 | 0.948 |
| 旧 CI SDK + 现场 URDF | -0.728 | 0.870665 |
| 旧 CI SDK + 对照官方 URDF | -0.7310383 | 0.8706646 |

用现有纯函数运行了 12 个数据用例（3 个组合 × 0.87/0.9/0.948/0.949）：
现场组合在位置守护层接受 0.9 和 0.948，拒绝 0.949；旧 CI 组合拒绝 0.9。
这些是纯位置校验结果，完整控制还要求认证、反馈、速度、控制权等条件；没有发送运动命令。
Web 的 0.95 与 Servo 的 0.948 之间保留既有停止余量。本次不改 Web、守护、模型或硬件限位。

## CI 验证环境

实机不存在 docker、podman、nerdctl、ctr、apptainer、singularity、buildah 命令；
已检查 Docker/containerd/rootless Podman 常见 socket，也均不存在。
没有安装容器组件、启动守护进程或触发远端 CI。
本机 ROS Humble 的 /tmp 构建和双模式测试不能代替 ros:humble 容器实际运行。

## 证据与剩余事项

归档 /home/dog/agx_arm_archive/2026-10-19/limit-review/：
SDK 路径历史、三个版本的 blob 对照、完整源码快照对照、安装 RECORD 检查、limit-layers.json 和纯函数计算脚本。
MANIFEST.json 保存文件哈希；Phase 8/9 原归档均保留。

尚待：厂家/现场确认 URDF 和硬件范围；真实容器 CI；人工验收清单和物理回归。
本轮不因来源匹配就放宽限位，也不将审查通过等同于部署或合并许可。

## 对齐后的验证结果

SDK wheel 仅安装到 /tmp/agx_sdk_baseline_test；该目录的 236 个源码/类型文件再次与现场逐字节一致。
12 包在 /tmp/agx_sdk_baseline_review 独立构建成功，未使用 live install 作为 overlay。
production/debug 各 691 项：valve_detector 471 通过、HM 85 通过、driver 134 通过和 1 项原有版权检查跳过。
两个模式均为 0 失败、0 错误、0 隔离拒绝；整体覆盖率 41.31%。
该结果来自本机 ROS Humble 测试，GitHub/ros:humble 容器本轮没有执行。
SDK 原始归档、双模式 JUnit/coverage/HTML 报告另存上述 limit-review 目录。

## 用户确认：保留现有限位，待现场验收

用户答复：“暂时没有，保留现有限位并列为验收项”。
保留现场 URDF、SDK、Web 和 Servo 守护现值，不自动替换模型或调整限位。
Nero J6：URDF/Web 上限 0.95 rad，现场 SDK 上限 0.959932 rad；按候选守护默认 0.002 rad 余量推导，上限 0.948 rad。
厂家型号/固件限位依据与真机范围验收继续标为未完成；取得资料后再审查。
本次仅记录决定，未部署、未操作硬件或服务；合并 main 和 verified tag 仍需后续验收与明确批准。
