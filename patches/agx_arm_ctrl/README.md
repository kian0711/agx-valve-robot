# agx_arm_ctrl 上游与本地补丁

## 固定基线与维护方式

方案A：本地fork/补丁分支。官方仓库：https://github.com/agilexrobotics/agx_arm_ros ，分支ros2。
固定commit和tree见upstream.json。17次驱动路径历史加当前分支头参与比较；
基线中18个驱动包文件有16个逐字节相同，另两个为节点和package.xml。
这是内容最接近的维护基线，不是对最初克隆来源的推断。

直接HTTPS Git传输超时，改用官方GitHub REST的tarball和Git数据：96个blob、29个tree及原commit均验证Git SHA1。
提交原始author/committer时区以哈希匹配恢复；不是将压缩包重新提交并冒充上游。
随后git fetch已验证的本地Git对象镜像进入fork。仅保留这个精确浅快照，未获取父提交对象；
后续网络恢复后可从官方upstream补全历史。没有创建或推送任何GitHub仓库。

bare fork：/home/dog/agx_arm_archive/2026-10-19/phase8/agx_arm_ros_fork.git。
分支upstream-ros2指向官方基线，productize-agx-driver为四个补丁提交；哈希见upstream.json。
工作空间productize继续维护现有驱动，补丁分支使用上游原目录布局src/agx_arm_ctrl。

## 补丁清单与用途

按series顺序应用。前三份保留Phase 8记录；第四份记录Phase 9格式与离线测试基础设施，不改变安全逻辑。

| 补丁 | 用途 |
| --- | --- |
| 0001-independent-safety-guards.patch | 两个独立守护及双模式测试：维数/关节名/目标数值、限位交集、模型速度、反馈距离、连续帧约束、示教停稳/反馈更新与异常状态。仅math/time，不读取mode。 |
| 0002-driver-gates-and-mode-logging.patch | 现有自研节点改动：Servo/示教状态、心跳与看门狗、SDK流式入口、停稳切换、控制门互斥、遥测、限位与速度；模式仅配置启动日志，保留INFO兜底与测试。 |
| 0003-runtime-dependencies.patch | 声明std_msgs、trajectory_msgs、python3-yaml及agx_studio_common依赖；保留上游维护者和Apache-2.0许可。 |

第二份补丁涉及__init__、_load_parameters、_init_agx_arm、publishers/subscribers/services，
_servo_gate/_halt_servo/_servo_lease/_servo_watchdog/_servo_trajectory、_drag_teach_callback、
_check_can_control/_control_gate_callback。节点和两个守护源码与Phase 7结束时完全一致。
完整差异见对应patch，不能遗漏应用。

## 只读代码验收的重放方法

以下仅处理/tmp检出，不启动节点或服务：

```bash
git clone --branch upstream-ros2 /home/dog/agx_arm_archive/2026-10-19/phase8/agx_arm_ros_fork.git /tmp/agx-driver-review
git -C /tmp/agx-driver-review checkout --detach cf618ec0978d4e410728c2bdaf9ecf3b2e5e0252
PATCHDIR=/home/dog/agx_arm_ws_productize/patches/agx_arm_ctrl
(
  set -e
  while IFS= read -r patch; do
    git -C /tmp/agx-driver-review apply --check --index "$PATCHDIR/$patch"
    git -C /tmp/agx-driver-review apply --index "$PATCHDIR/$patch"
  done < "$PATCHDIR/series"
)
```

也可在网络正常时clone官方ros2仓库，然后固定同一cf618ec0978d4e410728c2bdaf9ecf3b2e5e0252再顺序检查。
每份check针对前序补丁已应用的状态；最终整棵树SHA与fork分支一致。
本轮/tmp/agx_phase8_apply完成以上检查，24个驱动包文件与productize一致，随后只在/tmp构建和运行隔离测试。
构建使用现有ROS/SDK及Phase 7公共包作为只读overlay，未证明全新系统可离线安装所有依赖。

## URDF：差异证据，不自动恢复

官方父仓库gitlink：`680fa925cd00db7e2628563d2edc5540963045de`，仓库：https://github.com/agilexrobotics/agx_arm_urdf 。
现场是32个普通跟踪文件的定制部分导出，不是初始化子模块；与固定gitlink的164个文件相比：
8个相同、12个共有文件不同、缺144个、另有12个现场文件。不能执行submodule update/reset替换现场模型。
5次nero_description.urdf历史中未找到现场URDF的逐字节对应版本；近似匹配不足以证明来源。

J6限位：上游[-0.7330383, 0.8726646] rad，现场[-0.73, 0.95] rad；
其余关节的origin/axis/limit/parent/child相同。这不代表visual/inertial/网格相同，网格和xacro差异见JSON。
本阶段仅核查，没有改变URDF、模型速度或限位；模型来源与J6差异须在后续审查/真机合并验收前明确。

## Phase 9 同步

新增0004-formatting-and-offline-tests.patch：修复现有flake8/docstring门禁，声明pytest-cov并加入离线插件。
三个运动相关源码去除文档字符串后，两个守护AST相同；驱动仅将TYPE_CHECKING导入移到文件顶部。
其余运行代码AST相同；setup增加测试依赖并移除重复glob导入，RViz launch移除未用Node导入。
插件同时保存在fork根test_support/，conftest向父目录查找，兼容两种仓库目录层级。
四份补丁在/tmp/agx_phase9_apply顺序apply --check成功，整树SHA匹配fork，25个包文件及2个插件逐字节一致。
Phase 9双模式测试/覆盖率及当前剩余门槛见docs/phase9/README.md；下面为Phase 8历史结果。

## Phase 8 历史验收边界

三份补丁顺序git apply --check成功；独立守护测试production/debug各65项一致通过。
现有6项失败、rosdep环境限制及用户真机回归门槛继续保留；未合并main或设置verified tag。
后续更新先在/tmp固定新上游、重放/复核补丁、运行守护测试，再由用户完成真机验收。
上游更新、子模块更新与部署/服务操作分别审查。

## 2026-10-20 集成分支补充

series新增第五份0005-field-servo-position-stream.patch：从1243b44驱动实现增量移植关节位置模式、锚定积分与原始/派生目标双重校验。前四份及归档fork分支保持历史状态，未改bare归档。五份补丁在/tmp/agx-field-integrate-20261020/driver-replay-D-final顺序apply --check/--index成功；25个驱动包文件和2个隔离插件逐字节一致，整树与SHA见field-integration-review.json。

未扩大硬限位或模型速度；没有引入WIP前瞻。现场0.005rad回退容差与新增碰撞排除暂缓，保留候选0.002rad边界及原碰撞检查。实机SDK模式切换与停稳需人工验收。

收尾核对：Servo启动先读取新鲜关节反馈，再切换SDK模式；反馈失败时不触及模式开关。最终补丁元数据指向五补丁重放树，四补丁历史摘要保存在historical_phase9；归档fork分支仍未修改。

## S 组重验准备：停止链诊断

第六份补丁仅增加停止链时间戳，不新增 SDK 调用，不修改守护或停止条件。六补丁已在 /tmp 重放并逐字节核对驱动包；结果见 stop-trace-review.json。SDK 返回时间不是 CAN 帧时间，Servo 暂停应答不是实测停稳。

## 严格 snapshot 验收统计

0007 仅向已有 stamp_target 调用传入 node，用于首次实际 SDK 输出后记录执行开始。没有新增 SDK/CAN 调用或更改模式与守护。七补丁已离线重放并核对25个驱动文件一致，见 strict-snapshot-review.json。
