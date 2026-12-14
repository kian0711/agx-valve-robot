# Arm 2.3 只读宿主适配

仅供同进程、单线程、已认证的离线宿主接线。模块不轮询，不创建节点，不接收客户端命令，不负责鉴权，不连接设备。当前生产端未提供全部证据，直接使用现有快照时禁止放行。不要为通过检查而补零或复制模拟样本。

## 接线

```python
from agx_arm_bridge.arm_host_readonly import ReadOnlyArmHost
from agx_arm_bridge.arm_decision import ArmDecisionCore

reader = ReadOnlyArmHost(clock_ns, producer_instance)
shadow = ArmDecisionCore(reader.read_input)
complete = reader.ingest(producer_instance, producer_seq, full_snapshot,
                         status=arm_status, evidence=trusted_evidence)
decision = shadow.tick()
for topic, header, data in reader.records():
    web_state.publish(topic, header, data)
```

- 宿主提供同一开机周期的单调时钟、预绑定的唯一生产实例、源端递增序号和同一批次的脱敏数据。不得从客户端包、HTTP 快照或展示缓存构造证据。进程内类型约束无法替代可信调用边界。
- `full_snapshot` 对应 `arm_state.snapshot` 完整输出，`telemetry` 对应 `Bridge.pump`。若旧版本缺少 `jog_session`，仅能使用同一次采样的 `_jog_snapshot` 补齐。状态消息使用 `AgxArmStatus` 的属性结构，不能从精简视图还原。
- `SourceEvidence` 只接受原始生产者在采样处提供的事实。时间为 Jetson 单调纳秒。七个 `motor_ns` 按 joint1 到 joint7 排列，`joint_names` 为原始 JointState.name 元组，速度按此顺序重排。host_ns 取所有依赖的宿主活动、开机、控制器、Servo 和流状态中最早的真实观测。admission_ns 对应原准入和停止门的真实核验。
- `ingest` 返回证据完整性。即使返回 True，也须由独立决策核心检查故障、模式和各项门禁。宿主须在每次输入、失败和静默期间持续调用 shadow.tick()。适配器无定时器。旧实例、重复序号、任一非递增或未来源时间均使先前证据失效。只提交全部源均有更新的批次，不能重标缓存。
- `snapshot()` 返回三路独立副本。`records()` 产生相对路径、Header、data。Web 使用 StateAdapter.publish，G11 展示缓存使用 /robot/v1/ 加相对路径，现有缓存消费 arm/state、gripper/state。展示数据没有授权能力。无绑定的活动会话及未确认停止禁止准入。旧 event 不能合成 Ack，夹爪事件保持 unknown。观测到停止后本实例锁存未知，后续 idle 无权解除。
- 断开时调用 reader.close() 并让原核心继续核验停止。重启必须由可信宿主显式绑定新实例、核实原停稳和重新授权。不得通过换实例清除未确认停止、重放旧操作或自动恢复。

## 生产端证据缺口

| 现有来源 | 缺少的证据及处理 |
|---|---|
| agx_arm_ctrl_single_node 的 JointState、PoseStamped、GripperStatus | SDK 时间未证明与主机单调时钟同域。电机速度分别采集，缺各轴采样时间。TCP 发布未设置 frame_id。禁止以回调到达时间或默认坐标系替代 |
| AgxArmStatus | 无 Header。当前发布函数写入通信和限位数组，但未给标量 err_status 赋原始值。必须独立提供 raw_error 和状态采样时间。已报告非零故障优先保留 |
| Bridge.pump、arm_state | telemetry 约 200 ms 一次，fresh、*_at、展示生成时间均无法证明每个字段的源时效。需提供原始关节顺序、活动与夹爪流状态来源时间。反馈要求小于 800 ms，守护输入小于 200 ms |
| 互锁与原准入 | 需要独立的底盘互锁、下层失联监督和原控制链准入结论及各自时间。jog_ready 不能替代它们。当前实现保守要求完整的原装夹爪反馈，缺失时禁止新准入 |
| 会话、帧和停止 | 旧事件缺可信 session、逐帧 result_observed_ns 及独立 stop_id 和关闭回执。只发布可核实的状态，不接入 G11 控制确认，不生成执行结果 |

## 隔离复测

在统一前台锁内使用已有 ROS 和源码测试环境，进入 agx_arm_bridge 包目录，将本包、agx_studio_common 和 agx_studio_web 源包根目录加入 PYTHONPATH。

```sh
ARM_HOST_TIMING=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider test/test_arm_host_readonly.py
```

计时包含 ingest 到三条展示记录生成，预热 100 次、采样 3000 次。排除夹具构造、设备采集、网络、订阅者和运动执行。正向样本只存在于测试中。
