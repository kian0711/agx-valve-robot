# Nero 发布证据旁路 2.4

默认关闭。没有启动参数、新发布者、设备访问、订阅者、后台线程或定时器。保留原 AgxArmStatus 标量、各状态消息和发布顺序。仅供可信宿主做进程内离线核验，未接入运行服务。

## 接线

- 生产端构造函数的仅关键字参数 `collect_feedback_evidence` 默认为 False。仅显式 True 且已有机型配置为 Nero 时创建一个 PublicationEvidence。现有入口不传此参数。离线验证直接使用脱敏输入和未绑定的发布方法，禁止为测试构造节点。
- 发布线程在原有读取点摘取标量，完成一次发布循环后替换 `publication_evidence.latest`。深度 1，实例和 seq 标识发布轮次。该序号不能证明设备采样。丢失反馈后 retire 永久停用该实例。采集中或失败时 latest 可为 None。
- 已认证宿主只能在确认同一轮次、同一实例且有完整快照对应关系时调用 `agx_arm_bridge.arm_publication.ingest_publication(reader, publication, full)`。reader 使用预绑定生产实例。当前 ROS 链路没有提供这种绑定，不能拼接最近一次的两路数据。不要轮询 latest 充当新样本。明确退役时传 None 关闭 reader。
- 旁路只保留非零故障作为拒绝证据。完整 16 位值及零值保留在诊断记录中。没有可用的真实采样时钟，故不填 SourceEvidence 的时间、TCP 坐标、下层监督、控制准入和底盘互锁。旧链路和宿主安全检查继续有效。

## 本机 SDK 源码证据

核查对象为 Jetson Python 3.10 的 pyAgxArm 1.0.0 和 python-can，以下路径相对 pyAgxArm/protocols/can_protocol。

| 来源 | 能确认的语义 |
|---|---|
| drivers/piper/default/parser.py 的 decode_2A1_status 及 Nero 派生 Codec | 将状态帧末两字节解为无符号 16 位 err_code。msgs/nero/default/feedback/arm_feedback_status.py 将位 0 至 6 映射为通信标志、位 8 至 14 映射为限位标志。保留完整原始字，不反推未映射位 |
| drivers/core/table_driven.py | 先改缓存对象，再写入 rx_can_frame.timestamp。SocketCAN 使用 SO_TIMESTAMPNS 接收时间。两者都无法证明采样时刻或原子配对。bits_match 只核对可见标志，不证明同一采样 |
| drivers/nero/default/driver.py 和 versions/v111 | 关节角将四个分片组合，位姿将三个分片组合。聚合 timestamp 取遍历中最后可用分片，不能代替各轴最老采样时间。TCP 转换注明 base frame，仍缺到 ROS base_link 的配置证明 |
| drivers/nero/default、versions/v111、v112、v120、v121 | default 和 v111 的 get_motor_states 将 velocity 置零，v112 继承 v111。v120 保留原反馈，v121 继承 v120。本轮未读取实机固件。不可据此用零速度确认停稳 |
| agx_arm_ctrl/effector/agx_gripper.py | 包装对象复制 gs.timestamp。夹爪状态与关节消息内的夹爪各有独立读取，本旁路仅标记 GripperStatus 所用来源 |

所有 *_rx_s 为 SDK 接收时间诊断值。nonadvancing 记录相对本实例最高接收时间未前进的来源，数字 1 至 7 对应各电机。重复、缺失和乱序均不产生新采样时间。未保存 SDK 可变引用。

## 尚需生产端提供

1. 同一开机时钟下可核验的原始采样时间及采样编号，覆盖四组关节、七轴电机、三组位姿、机械臂状态和夹爪。需要原子冻结值、故障字、时间、来源和固件速度有效性。
2. 可信的坐标系与 TCP 标定标识，以及从生产轮次到桥接快照的实例和样本关联。现有发布轮次不能代替反馈身份。
3. 独立的底盘互锁、下层失联监督、原控制准入、控制器和停止闭环反馈。宿主需继续按真实观测时效拒绝缺失或迟到数据。

## 离线测试

使用统一前台锁及项目已有 ROS 测试环境，在两个 Arm 源包根目录和 agx_studio_common 已加入 PYTHONPATH 后，从 agx_arm_ctrl 包目录运行下列命令。

```sh
ARM_PUBLICATION_TIMING=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -B -m pytest -q -p no:cacheprovider test/test_publication_evidence.py
```

真实 SDK 解码器只接收进程内合成记录，发布函数仅写内存接收器。计时交替执行开关两组，每组预热 100 次、测量 3000 次。未计入真实设备、ROS 传输和线程调度周期。
