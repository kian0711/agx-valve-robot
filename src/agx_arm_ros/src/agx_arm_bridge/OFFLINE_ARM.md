# Arm v1 离线适配与回放

仅用于 2.1 契约对照。模块没有 ROS、硬件、网络或运行服务入口。只在同一线程按顺序喂入测试数据。
从工程总入口进入 src/agx_arm_ros/src/agx_arm_bridge 目录后可执行以下隔离回归。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider test/test_offline_arm.py
```

## Web 和 G11 共享夹具

```python
from agx_arm_bridge.offline_fixtures import Replay, read_fixture, display_records

idle = read_fixture()
r = Replay()
r.sample()  # 显式模拟一次健康观测
g = r.session("G11", centered=True)
assert g.request("arm/session", op="begin", space="xyz")["phase"] == "accepted"
for frame in (1, 2):
    r.advance(50)  # 虚拟时间，20 Hz 仅为测试预算
    r.sample()
    ack = g.request("arm/jog", frame=frame, space="xyz", axes=[.25, 0, 0],
                    speed_mm_s=5, speed_deg_s=3)
    assert ack["frame"] == frame
view = r.arm.snapshot()
records = list(display_records(view))  # Web StateAdapter.publish(path, header, data)
assert view["legacy_jog"]["jog_session"]["state"] == "active"
stop = g.request("arm/session", op="release", space="xyz")
assert r.stable(stop["stop_id"])["phase"] == "stopped"
```

- read_fixture 和 snapshot 返回独立副本。arm/state、arm/feedback、gripper/state 的 header 含源观测时间、有效性和年龄。arm/events 是有界历史，按独立事件序号检测缺口。legacy_jog 仅用于旧精简视图。消费者不得用这些副本授权运动。
- Replay 默认缺少全部观测。sample 每次明确构造一份全新的健康样本，连续故障需逐次传入覆盖项。单纯推进时间用 advance 后调用 arm.tick，读取快照不会推进核验。每次回放结束丢弃整个实例及去重记录。
- SimArm(clock_ns, observe) 的 observe 由受信测试宿主提供 Observation。只有宿主可以给出控制门、底盘互锁、下层监督、原准入结论及停止回执。guard_ns 在本模拟中保守采用小于 200 ms 的有效期。该值没有修改现有参数。缺少任何必要结论即拒绝。legacy_ok 代表原控制链判定，模拟器不实现安全规划或物理执行。
- bind 由宿主完成可信身份及原有回中、开关、来源验证后调用。session 是模拟登录成功的便捷方法。固定轴按键需 Web 的 fixed_button=True。legacy 只适配受支持的已认证按住、释放和旋钮事件，传入 http=True 检查 HTTP 协议。旋钮先建立 gripper 会话，旧 seq 映射至 original_seq。失能仍留在原路径。
- 本地扩展字段 instance、owner、frame、original_seq、stop_id、stop_unknown、原始状态和夹爪反馈仅用于测试。使用 Adapter.packet 在最早可信接入点打戳，排队时保留原包。request 内联处理，defer=True 仅将普通请求送入有界队列，pump_one 消费一条。帧只缓存当前所有者的最新值，返回值用于观测，无同步网络确认。
- 断开调用 arm.disconnect(binding)。停止期间传入匹配 closed_stop_id、closures_ok 和独立的新样本。unknown 锁存至本次回放结束。stable 是合成证据生成器。长任务通过 callback 模拟进度和已核验的结果，task_status 仅供测试查询。action_budget_ms 为可配置的虚拟任务预算，默认 15 秒，仅用于模拟超时。模拟夹爪要求已经使能，既不模拟自动使能，也不在失联后重试。
- 这些数据不构成设备鉴权、独立看门狗、控制器对齐、运动路径或实际停稳验收。真实入口、既有安全检查和输出权限保持不变。

## 旋钮与订阅关联

- begin 后 arm/state.mode 为字符串，正常跟随模式为 "1"。owner 保存 session、client、seq、space 和 state，header.instance 区分服务重启。starting 仅表示已受理，尚无输入，active 也不证明物理执行。
- gripper/velocity 的 accepted 和 frame_result=unknown 仅证明受理。模拟宿主显式注入同一所有者的夹爪反馈，再调用 arm.confirm_grip(key, frame, result, observed_ns)。仅对当前帧关联，旧帧、重复证据、取消后的结果和不同所有者都不能续期或完成新帧。
- enabling 对应准备阶段，streaming 为模拟流结果，holding 为保持请求的模拟反馈，grasp_holding 为接触保持观测。只有不同的新鲜反馈和匹配的停止回执才能产生 stopped。没有可靠证据时禁止推断执行、保持或停稳。G11 应按实例、会话、client、操作 seq、frame 关联原事件，另取 original_seq 或由自身帧表反查。
- arm/state 保留原 error、arm_status、fresh、mode_fresh、boot_ready 和 stop_pending，arm/feedback 提供原速度，gripper/state 提供 enabled、fault、stall_protected、stream_owner、stream_error、grasp_holding 和机械臂忙碌、示教、保存位等本地兼容字段。这些扩展没有修改共享 v1。
