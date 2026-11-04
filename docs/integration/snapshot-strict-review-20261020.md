# snapshot 异常严格核验（离线）

## 已实现的统计规则

每次异常输出一条 SNAPSHOT_EVENT：进程流标识、连续事件序号、异常类及所属模块、准确原因、最后抛出位置（文件/函数/行）、动作阶段、wall/monotonic 时间戳。完整 SNAPSHOT_DIAGNOSTIC traceback 仍首次及每50次输出。正常的 snapshot 返回携带原子 snapshot_diagnostics 检查点（累计事件数、记录故障标志和原 stop_fault_reported），用于识别最后一条丢日志；没有增加控制权限。

snapshot_boundary 也记录 readiness try 块之外的异常并保持原异常行为。诊断锁仅保护记录计数；原 telemetry、ready、停止请求及反馈判断不变。

白名单仅两处，文件/函数/行由 snapshot_acceptance.ALLOWLIST 固定，单测核对实际 raise 语句：

1. builtins.ValueError，准确文本“机械臂正在运动，请停稳后重试”，来自 Bridge._healthy 的既有速度门禁。
2. builtins.ValueError，准确文本“停止尚未确认，请等待停稳；仍移动请使用实体急停”，来自 WebArm.snapshot 的既有停止门禁。

还必须处于已证实执行开始、尚未反馈确认停稳的窗口内，且动作阶段为 executing/decelerating。category=readiness_rejection 仅为描述，不作为白名单。其他 ValueError（超时、限位、通信、故障等）一律不能豁免。窗口外异常一律失败。

## 窗口边界

- 连续点动：已有 SDK move_j 首帧调用返回后记 driver_execution_started；仅诊断调用传入 node，没有增加 SDK/CAN 调用。
- 规划：既有 arm_controller/follow_joint_trajectory 状态进入 EXECUTING(2)后记 planning_execution_started；仅 ACCEPTED(1)/CANCELING(3)不作为开始依据。
- 结束：原连续点动反馈停稳窗口通过，或原规划到位/低速稳定核验、回位脚本原有0.8秒反馈稳定核验通过后，记 feedback_standstill。现有判据原样保留。
- 松手、取消、驱动关门、暂停服务应答不会结束窗口；减速段包含在窗口内。缺执行开始或反馈停稳证据不会凭时间推定窗口。

## 不完整证据与回滚

SnapshotReview 按服务器 monotonic 时间排序事件，核对累计序号、进程流、检查点、必须存在的完整 traceback、窗口起止。缺记录、进程变化、重叠窗口、非白名单异常、窗口外异常、记录失败，均失败。原 stop_fault_reported 为真同样失败，白名单不会豁免原停止核验超时。

field_snapshot_watch.py 只有 --armed 才可运行现场监看。它只读取 /api/arm/status 和 journal，检查现有服务及候选路径。失败分支调用唯一的 rollback.sh --execute --field-ready；不能发送运动指令。默认及 --dry-run 不访问设备API、不操作服务。

collect_stop_chain.py 保存原 journal/STOP_CHAIN，提供 --checkpoint 时同时作最终严格核验；必须已观测到执行和反馈停稳才可通过。检查点应从监看器文件取得，采集范围须自本轮切换开始覆盖整个进程事件流。检查点时间之后的记录留给下一次核验；不丢弃检查点之前的异常。采集失败只有同时提供 --plan 与 --armed 时才能执行回滚；离线输入未通过只给失败状态。

每个S项保留 journal、stop-chain.json、snapshot-review.json、检查点及人工观察。S组全部通过后保留候选运行并停住报告，等待用户决定是否继续N/H/J；任一失败立即回滚；缺实际位移/目视停稳证据不能判S1通过。没有运行N/H/J。

## 离线验证范围

使用假反馈、假日志和回滚命令替身。覆盖：窗口外同类异常仍逐次记录并阻断、非白名单 ValueError、精确白名单只计数、减速段、缺事件/末条/traceback/检查点/停稳、原停止故障标志、未捕获 snapshot 异常、原门禁和数据返回、回滚命令接线。没有构造真实ROS节点、CAN或电机对象。

生产/调试全量结果与安装态结果见新准备包 TESTS.json。七份上游驱动补丁在/tmp重放，25个包文件一致；没有修改两个独立守护及limits.yaml。

本机重启后 boot 已变化。新准备包重新保存当前配置/权限与服务状态，复用经哈希验证且与当前live一致的原install备份，重新生成当前boot的生产模式、暂停自动回位标志和人工回位门禁。旧准备包保留归档。最终等待用户审核，不切换、不merge、不改live源码或9个WIP。

最终源码回归：production/debug各563通过、0失败；驱动包各134通过、0失败、1项原有copyright跳过。limits.yaml、servo_guard、teach_guard和continuous_jog与fe972cf逐字节相同。


2026-10-20 journal采集修复及真实live空跑限制，见 journal-evidence-repair-20261020.md。旧live缺新版证据，不得据此声称严格核验全部通过。
