# WebArm.snapshot 106 条异常：离线排查（2026-10-20）

## 结论与证据边界

确认的代码问题：snapshot 把操作就绪门禁产生的 ValueError 和程序异常统一记录为“exception handled (details omitted)” ERROR。正常运动期间 _healthy() 拒绝新操作也会刷该日志；原有返回给页面的 reason 并未丢失，但 journal 丢失了类型和 traceback。此次修复是诊断分类与采样，不改变控制判定。

不能恢复原106条各自的异常类型/关节速度：现场没有保存这些原始反馈。因此“106条全部是运动速度门禁”是证据强烈支持的解释，不是逐条实测确认。没有证据证明夹爪对象空引用。上轮仅凭这些历史 ERROR 判“状态反馈失败”证据不足，应区分历史门禁拒绝与当前状态故障；本轮保留原始回滚记录，不把它改写成已通过 S1。

## 现场时间线（设备本地时间，UTC+08）

| 事件 | 开始 | 完成 | snapshot异常条数 |
| --- | --- | --- | --- |
| 预回位轨迹 | 21:32:21.756827 | 21:32:23.331448 | 4 |
| saved_pose_move，seq=2 | 21:32:32.042789 | 21:32:47.149977 | 50 |
| saved_pose_move，seq=3 | 21:32:50.780317 | 21:33:05.804773 | 52 |

106条全部在以上执行窗口内，窗口外为0。首条21:32:22.253773，末条21:33:03.656876。预回位 oneshot 审计停止21:32:24.831710，门禁21:32:25.251210变ready。之后页面在21:32:31.761095、21:32:50.509051分别接受两次 saved_pose_move（不是本轮已执行S1），驱动/规划控制门随轨迹开启关闭。日志没有字段足以重建每次 _healthy 的 velocity 数组或内部 flags，不能伪造这些值。

原始证据根：`/home/dog/agx_arm_archive/accept-20261020-baseline-ddc78c7/reprepare-6636762/`：

- `field-evidence/prehome/journal.jsonl`：106条及3段轨迹；SHA256见测试 fixture。
- `field-evidence/prehome/oneshot-journal.jsonl`：arrived=true，max_error_deg=0.015。
- `runtime-private/logs/audit.log`：回位与两次saved_pose_move。提交的fixture不含凭据或会话标识。

## none 与 live 对比

snapshot 的 readiness try 块调用 _healthy、连续点动服务检查及门禁状态，不读夹爪对象。_healthy 仅检查机械臂反馈、关节、状态、速度；none 与 agx_gripper 使用同一规则。geometry() 在该捕获块之外，即使它失败也不会产生本次同名省略日志。

live ddc78c7+WIP 的对应 except 只有 reason=str(exc)，没有日志。只读检查20:19:57–21:26:20及21:35之后 agx-web journal，同名snapshot日志均为0；这不能说明live未触发同类ValueError。未对live运行函数、构造节点或触发运动。

## 离线复现与 traceback

使用现场记录的106个时刻、3段执行区间和回位actual_deg构造离线fixture；原始速度缺失，明确使用合成0.11 rad/s验证假设。调用实际 snapshot/_healthy 源码（AST提取），替代所有ROS/SDK和服务对象。none/agx_gripper均复现旧版106条无详情ERROR；新版首次及每50次保留完整诊断共3条；106次均仍jog_ready=false。恢复合成零速度且反馈新鲜后，原门禁规则正常返回ready。

以下是**离线合成反馈复现**的traceback，不是从原日志恢复的traceback：

```text
Traceback (most recent call last):
  File "/home/dog/agx_arm_ws_productize/src/agx_arm_ros/src/agx_studio_web/agx_studio_web/web_arm.py", line 628, in snapshot
    self._healthy()
  File "/home/dog/agx_arm_ws_productize/src/agx_arm_ros/src/valve_detector/test/test_snapshot_diagnostics.py", line 54, in <lambda>
    arm._healthy=lambda: healthy(arm)
  File "/home/dog/agx_arm_ws_productize/src/agx_arm_ros/src/agx_arm_bridge/agx_arm_bridge/arm_bridge.py", line 441, in _healthy
    raise ValueError("机械臂正在运动，请停稳后重试")
ValueError: 机械臂正在运动，请停稳后重试

```

## 修改

- 相同异常类型+消息：首次及每50次完整traceback；计数表最多32项。
- 记录类型、消息、category(readiness_rejection/unexpected_exception)、effector_type、关节/TCP/arm_status是否为空、接收monotonic时间和age、消息header stamp（没有header则明确null）。
- 同时记录关节位置/速度、arm_status/err_status、stop_verifying/planning_sync/teach/reseed/recovery/saved_pose等状态。字段仅用于诊断。
- 保持安全ERROR通道使production与debug/fatal均可见；不能仅以ERROR级别当作停不住或程序崩溃，须查看category、reason、当前门禁和人工观察。
- logger故障不允许改变就绪结果；原有异常仍作为reason返回，所有限制条件不变。
- Phase4静态检查只为这个已做运行测试的诊断委托增加精确识别，不移除其他异常日志检查。

## 验证与后续

相关完整production/debug结果见新准备包TESTS.json；定向14项覆盖none/gripper、预回位后/运动中/停稳、三种空反馈、停止/规划/示教门禁、未知异常完整traceback、日志故障隔离和106条时间窗口。

本轮不切换、不修改live、不碰CAN/电机。重新准备包后等待审核。原日志无法恢复的106条具体原因保持未决；下次若获准验收，应先读取新诊断和当前反馈，不因历史正常运动门禁日志直接认定S1失败。没有执行任何新的S项，也不宣称现场通过。

最终完整离线回归：production 546通过/0失败；debug 546通过/0失败。仅xacro原有DeprecationWarning。git diff --check通过。
