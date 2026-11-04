# S1 松手停止根因分析（2026-10-20）

## 初次只读分析结论（下方有现场事实更正及实现记录）

**定性：未定。** 本轮证据证明“有效点动未建立，S1 被阻断”，不能证明“机械臂停不住”，也不足以选定 B 或 C。候选 afa74b8 已回滚；当前 live 为 ddc78c7＋9 个 WIP。此次只读查证并写本报告，未切换、未操作服务/硬件、未改源码或保护策略。

- A（停止未及时送达/未生效）：服务器有接受停止、驱动关闭和软件反馈稳定记录，不支持直接断言 A；缺少客户端松手时间，仍不能排除客户端到服务器延迟。
- B（停止后保护/跟踪拖尾发帧）：没有逐帧时间戳。135 是整次驱动回调的累计计数，不能当成松手后帧数；最后一条碰撞减速日志在停止请求之前，不能据此认定 B。
- C（场景问题而非停止回归）：碰撞减速有明确证据，且 live 与候选有碰撞排除差异，值得优先核查；但没有接触对、距离、完整场景快照或同条件 live 对照，不能宣称已排除停止逻辑回归。

## 证据与时间线

证据根目录 E：`/home/dog/agx_arm_archive/accept-20261020-baseline-ddc78c7/reprepare-afa74b8/field-evidence-20261020/`。
已读取最终总结、完整验收记录、准备 MANIFEST、证据 MANIFEST、审计和服务日志；E 的 16 个证据文件 SHA256 均与证据 MANIFEST 相符。服务合并 journal 共 729 行，审计 55 行。验收记录保留历次追加段落，最终状态以末尾“未通过，已回滚”为准，不能采用前文历史“进行中”。

以下均为北京时间，聚焦状态快照保存完整的最后一次点动 seq=8（Z+）。此前 seq=2/3/4/6/7 也有启动、碰撞减速和停止记录，不能与 seq=8 的统计拼接。

| 时刻 | 可证实事件 | 证据 |
| --- | --- | --- |
| 20:12:26 | 前置回位 arrived=true，最大误差 0.02°；操作员另行确认停稳 | E/prehome-recovery-journal.txt；验收记录 |
| 20:15:18.900846 | seq=8 jog_start 接受，10 mm/s、6°/s | E/candidate-audit.log:46 |
| 20:15:19.045764 | 驱动本次会话 started_at；不是第一帧发送时间 | E/S1-readonly-arm-status.json 的 driver_report |
| 20:15:19.094950 | 最后一条已归档 Servo “Close to a collision, decelerating” | E/candidate-services-journal.txt:487；S1-servo-journal.txt:8 |
| 未记录 | 浏览器物理松手/指针事件，以及浏览器 stop 发出时刻 | 审计没有客户端事件时间；不可用服务器时间替代 |
| 20:15:21.775990 | 第一条 seq=8 HTTP jog_stop 接受；已进入提交/取消序列路径 | E/candidate-audit.log:47 |
| 未记录 | ROS 零速、租约 False、关闭驱动和暂停 Servo 请求各自的发送时间；最后一帧轨迹时间 | 代码可证明调用路径，不能补造运行时间 |
| 20:15:21.791671 | 驱动记录“按键松开，连续点动停止”，距第一条服务端审计约 15.681 ms | E/candidate-services-journal.txt:489 |
| 20:15:21.813615–21.954537 | WS/HTTP 同 seq 冗余停止接受 | E/candidate-audit.log:48–50 |
| 20:15:22.164145 | 软件记录“真实关节位置已连续稳定，停止已确认”，stop_confirm_ms=385 | E/S1-readonly-arm-status.json 的 last_jog_stop |
| 20:15:22.191007 / 22.192529 | 最后一轮 HTTP/WS 冗余停止接受 | E/candidate-audit.log:51–52 |
| 20:15:27.534634、20:16:03.641586 | 后续两次 saved_pose_move，为独立操作，不能算 seq=8 的停止拖尾 | E/candidate-audit.log:53–54；planning journal |
| 20:16:33.986159 | 状态快照采集时间，晚于上述操作；当时 servo_status=0 不代表点动期间一直为 0 | E/S1-readonly-arm-status.json |
| 20:19:54 起 | 结束验收并回滚，归档记录回滚成功及 ≥60 秒稳定验证 | E/field-rollback-20261020-201954.log、field-final-result.json |

驱动停止日志位于 `_halt_servo` 清除 active/control_enabled、按有效反馈执行保持位置调用之后。没有最后一帧的独立时间戳，也没有 CAN 抓包，不能把该日志时间当成最后一帧物理送达时间。软件停稳事件比首条 stop 审计晚约 388.155 ms；385 ms 是内部单调时钟核验窗口耗时，不是从人松手起算的实测制动时间。

### 三个数字的准确含义

- **135**：`agx_arm_ctrl_single_node._servo_trajectory` 每次调用 `move_j(target)` 返回后递增的 `sdk_frames`，从本次 `_servo_gate` 开启清零开始累计。不是底层 CAN 帧计数，也不是停止后 135 帧。`_halt_servo` 的保持位置调用不计入该字段。桥接端 118 个 output_frames 与驱动独立订阅/计数，不能把差值 17 当作停止后拖尾；128 是桥接输入 tick 数。
- **2.876 s（约 2.88 s）**：`ContinuousJog._stop` 在本次 continuous 活跃时记录的 `monotonic()-hold_started_at`，包括启动准备阶段；不是停止耗时。审计启动到首条停止相差 2.875144 s，与其吻合。
- **约 0.04 mm**：最后一次活跃 tick 的 TCP 相对按住起点位移向量 `[-0.002, 0.007, 0.036] mm` 的模约 **0.03673 mm**。这是净位移，不是路径总长、松手后滑行距离，也不证明已经产生足够运动可验收制动。该字段不会在停止核验期间持续更新。

软件稳定核验要求新鲜位置/状态、动作与驱动关闭、停止 future 清空，并满足至少 0.3 s 的低速位置窗口，或 1 s 的位置稳定窗口；本次记录为快窗口。原始反馈序列未归档，不能独立重算窗口或把该事件替代现场目视验收。

## live ddc78c7 与候选 afa74b8 的只读对比

对比使用 `git show ddc78c7:<path>` 的已提交内容，而非混入 WIP 的 live 文件。下表路径前缀均为 `src/agx_arm_ros/src/`；live 的桥接/Web 文件在 `valve_detector/valve_detector/`。

| 路径/环节 | 差异与判断 |
| --- | --- |
| live arm_ui.py → agx_studio_web/static/arm_ui-1.html:180 | sendRelease/releaseArm 的关键函数一致：松手关闭本地 holding，WS＋HTTP 发送停止，并在 150/400 ms 重发。因此审计六条停止符合冗余协议，不代表六次运动或网络故障。候选另保留认证、审计、Origin 策略。 |
| live web_arm.py → agx_studio_web/agx_studio_web/web_arm.py:211、324 | 同 seq 取消和 owner/hold 检查相同；首次有效停止后 owner 清空。之后相同 jog_stop 不必再次调用 `_stop`。不能仅凭多条审计认定核验窗口已被反复清空。 |
| live continuous_jog.py → agx_arm_bridge/agx_arm_bridge/continuous_jog.py:210 | **停止差异**：ddc78c7 在已有 stop_verifying 时保留计时与反馈窗口；候选每次进入 `_stop` 都重置。是明确缺失的抗重复停止修复，但本次 385 ms 核验及入口去重不能证明它导致了本次“不动”。可能影响其他保护停止/重复 stop 路径。 |
| 同文件 pump、_zero_velocity、_servo_status | AST 对比一致：零速并撤销租约；状态 3 允许 Servo 自身减速；-1/2/4/5 停止；反馈稳定门禁相同。没有把状态 3 改成绕过碰撞。 |
| live arm_bridge.py → agx_arm_bridge/agx_arm_bridge/arm_bridge.py 的 _stop | 实质逻辑一致，仅注释差异。连续 Servo 关闭自身驱动/暂停，不必走 MoveIt 轨迹取消；规划路径仍取消 action/controller 并关闭 gate。缺少 MoveIt cancel 日志不能单独判定连续点动未停。 |
| agx_arm_ctrl/agx_arm_ctrl/agx_arm_ctrl_single_node.py:480 | **停止差异**：候选仅在 was_active 时恢复 SDK 自动模式设置，live 每次调用都设置；两者均先关闭 active/control_enabled，再按有效反馈保持位置，关闭后拒收后续 Servo 轨迹。 |
| 同文件 _servo_gate / _servo_trajectory | 候选先核验反馈再切 J 模式；两者均按 Servo 速度积分生成受守护的目标，0.2 s 租约与反馈/限位检查保留。 |
| agx_arm_bridge/agx_arm_bridge/continuous_jog.py:337；live cartesian_tracking.py | **跟踪差异**：ddc78c7 新增 XYZ 横向误差/姿态闭环修正，候选仍发所选轴速度。可能影响跟踪质量，现有资料不能量化其对本次微小位移的贡献。 |
| agx_arm_ctrl/agx_arm_ctrl/servo_guard.py | **限幅差异**：ddc78c7 对七关节位移统一比例缩放以保方向；候选逐关节截断。两者均保留 0.02 rad 反馈约束与模型上限。本次快照没有足够逐帧数据确定是否触发截断或导致根因。 |
| agx_arm_moveit/config/agx_arm.srdf.xacro:49 附近 | **碰撞差异**：live 对 Nero 额外禁用 gripper_flange–link5、gripper_base–link5 两对碰撞；候选没有这两条排除。不能未经几何核对直接移植。 |
| valve_detector/config/continuous_servo.yaml、launch/continuous_servo.launch.py、agx_arm_moveit/config/agx_arm.srdf | 两个提交这些文件内容相同；xacro 的排除差异仍然存在，不能因此说碰撞配置完全相同。 |

当前 live 仍有原 9 个 WIP，因此未来在 live 上做实验代表“ddc78c7＋WIP”，不是纯 ddc78c7 对照。此次未安排物理重复试验，未并入 WIP。

### 其它证据边界

Servo 日志有 8 条碰撞减速警告（20:14:41 至 20:15:19），状态码 3 对应 `DECELERATE_FOR_COLLISION`。没有具体碰撞对、最小距离或连续缩放系数，不能认定正是上述 link5 两对，也不能凭最后一条警告结束时间推定保护解除。

合并 journal 包含切换开始时原 live 退出的 traceback（1–40 行），不能混作候选 S1 崩溃。另有场景相关警告：Servo 无 octomap 传感器插件（170 行）、规划点云插件加载失败（262–264 行）、camera 与 world TF 不连通（352–356 等行）、初始 get_planning_scene 请求失败（265 行）。这些需要场景完整性核对，但没有证据把其中任何一条直接归为本次停止根因。20:15:21–22 的 snapshot 异常已脱敏，缺少异常正文，不能确定是预期停止门禁还是其它错误。

## 是否改代码、建议方案与测试（尚未执行）

**现阶段不能据此批准修改碰撞/限位/停止策略。** 建议先批准一组最小诊断与回归工作，再决定控制行为修复：

1. 在隔离离线测试中复现候选重复 `_stop` 重置窗口问题；若批准，仅移植 ddc78c7 的“核验中保留现有窗口”改动，保留首次停止初始化、故障处理、新指令禁入和全部阈值。该项是明确代码差异修补，不能包装为已证实的 S1 根因修复。
2. 增加按 seq 关联的客户端释放、服务端接收/处理、租约关闭、驱动最后目标及保持调用、停稳核验时间记录；区分正常目标与停止保持计数。记录用于测量，不增设补偿运动，不放松保护，也不记录凭据。浏览器与主机时钟须校准或明确误差。
3. 使用归档姿态与两版未修改模型，在隔离无硬件环境检查最小距离、碰撞对及实际加载 SRDF/场景；明确自碰撞还是环境碰撞。归档缺完整场景时只能验证假设。暂不移植 XYZ 跟踪、关节统一缩放或两条碰撞排除。

建议补测：重复 HTTP/WS stop 与保护 stop 交错时窗口不被重置；关闭租约后排队 Servo 目标不能再次送 SDK；停止保持调用独立计数；反馈过期/仍运动不得确认停止；核验期间不能重启；状态 3 减速与状态 4 停止保持原策略；同姿态两版模型的碰撞结果与限幅方向差异。全程采用假 SDK/离线数据，不实例化真实硬件。

**不建议现在原样仅重跑 S 组。** 先解释为何有效点动未建立并补齐可关联证据；满足条件并重新获现场授权后可优先 S1，再 S2–S5。即使 S 全通过，N/H/J 尚未执行，不能据此宣告全部验收通过。若批准现场 live 对照，由操作员执行，助手只记录，保持配置与保护不变并注明 WIP 基线。

## 本轮交付范围

新增本报告；未改控制代码/测试、未提交、未 merge、未 switch、未修改 live 或运行配置、未发运动指令。证据校验 16/16 通过；本轮未运行新增软件测试，也未重新进行现场验收。后续代码修改需用户先批准上述方案。


## 现场事实更正：夹爪已物理拆除（用户确认）

用户确认本机夹爪已拆除，以后可能装回。原候选仍按 agx_gripper 加载夹爪模型，因此**夹爪模型及其碰撞对与现场实物不符**。修正方式是按站点配置选择实际末端执行器，不是关闭碰撞检测或给不存在的夹爪增加 disable_collisions。

这确认了 C 类“模型/场景不符”问题存在；归档未记录具体接触对，尚不能断言它是 S1 全部现象的唯一原因，亦不能把软件停止确认当作物理 S1 已通过。原始日志和初次分析保留，不改写历史证据。

### 本轮实现

- `deploy/config/site.yaml` 的现有 `arm.effector_type` 设为 `none`，仅修改候选源码与 /tmp 安装产物。本机 live、已有验收 install、私密配置与 systemd 均未变更。
- 原 URDF/xacro 已支持 none/agx_gripper；保留夹爪代码和模型。修正裸 Nero SRDF 中引用不存在 end_effector 的六条悬空碰撞排除。none 模型无夹爪 link/joint/group/controller/碰撞对；agx_gripper 原有碰撞检查和排除表保持原样，未加入夹爪–link5 两组排除。
- Servo 启动默认值、planning 启动和 Web 三维显示按同一站点配置选择。none 规划启动无需夹爪位置/速度反馈；只为真实机械臂关节生成种子，MoveIt 参数不加载夹爪关节限速项。机械臂各关节原有限位、限速均保留。
- 夹爪命令、行程查询及底层发送入口在 none 下拒绝操作；对外显示“未安装末端执行器”，不会创建 CAN Bus。工作流记录、调整、执行已有夹爪步骤也拒绝；Web 夹爪按钮隐藏并禁用。agx_gripper 路径保留原反馈、行程及力度检查。
- 保留重复停止修复：同一次 stop_verifying 的计时与反馈窗口不被重复 `_stop` 清空；首次初始化与全部停稳阈值、新运动禁入规则不变。
- 测试覆盖两种模型展开、所有 SRDF 碰撞对引用有效性、MoveIt 控制器/限速参数、Web 模型、Servo 配置、无夹爪规划启动、驱动末端初始化（假 SDK）、接口拒绝及重复停止窗口。有夹爪路径继续运行原回归。

### 后续装回夹爪的配置接口

将候选站点 `arm.effector_type` 改回 `agx_gripper`，经独立构建和重新准备/授权后，driver、planning、Servo、Web 使用同一安装版 site.yaml。当前不是热切换接口；不能在运动中只改某一个组件的配置。本轮没有执行切换、部署或服务操作。

相机手眼标定仍使用 gripper_flange 父坐标系。裸臂模型不再包含该坐标系，不能未经测量把旧标定直接改绑 link7。原标定保留；涉及视觉/相机 TF 的验收另行核对，当前不宣称通过。

### 复验建议

本轮完成后停住。**只建议重新准备并申请重跑 S1–S5，暂不推进 N/H/J。** S1 必须先由现场人员确认有效、受控的低速点动，再观察松手真实停稳；若仍不动/出现异常，保存对应场景与时序证据，不能关闭碰撞保护继续试。所有切换及现场动作仍须另行授权。

### 本轮验证结果

- /tmp 独立 colcon 构建：agx_studio_common、agx_arm_bridge、agx_task_workflow、agx_studio_web、agx_arm_moveit、valve_detector 共 6 包成功；未写 live/验收 install。
- valve_detector 及拆包实现回归：production **529 通过 / 0 失败 / 0 错误 / 0 跳过**；debug **529 通过 / 0 失败 / 0 错误 / 0 跳过**。均启用离线隔离插件、PYTHONDONTWRITEBYTECODE=1、-p no:cacheprovider。已有 xacro 弃用警告保留。
- 实际 UI display 函数的假 DOM 执行：none/agx_gripper 两种场景通过，按钮隐藏/禁用与恢复符合配置。
- 初轮暴露裸臂悬空 SRDF 引用并已修正；有夹爪测试替身补充明确型号、站点默认预期改 none、仅更新受影响 workflow UI 快照。新模型测试导入 ROS launch 会改变全局 Logger 工厂，已在该测试文件恢复工厂，原安全日志测试未放宽。
- git diff --check 通过；live HEAD 与原 9 WIP 内容/mtime 均保持冻结基线。本轮工作区改动未提交，分支 integrate/field-20261020 的 HEAD 仍为 afa74b8。
- 证据：`/tmp/agx-effector-none-20261020/` 的 build.log、test-production.log、test-debug.log、results-*.xml、ui-test.js、verification-summary.json、source-manifest.json。没有执行物理验收；旧 PREPARED/switch-plan 不代表本轮新源码已准备就绪。


## 2026-10-20 本轮提交与 S 组重新准备

本轮将末端配置、重复停止核验窗口修复及停止链诊断作为新候选提交；此前“未提交/afa74b8”描述是历史状态。实际候选 commit 以新准备目录的 PREPARED.json 为准。

- 本机站点 effector_type=none；保留 agx_gripper 配置与接口。模型不加载不存在的夹爪及其碰撞对，夹爪操作返回“未安装末端执行器”。不是关闭碰撞检测。
- 重复停止请求复用第一次停止的反馈核验窗口；停稳阈值、限位、限速和碰撞保护保持原值。
- 新增 STOP_CHAIN JSON 日志：web_received、bridge_stop_dispatch、servo_pause_ack、driver_gate_closed、driver_hold_submitted、driver_halt_complete、feedback_standstill。服务应答成功与否单独记录。
- 浏览器在 releaseArm 入口采集 release_wall_ms，同一按键的三次停止发送保持同一时间。这是客户端观察到的松手/失焦处理时间，不是精确物理触点时间；客户端与服务器未同步时不能直接相减宣称网络延迟。
- 服务端日志带 wall_ns、monotonic_ns；Web/bridge 用 seq 关联。驱动通过 session_started_at、时间区间及 sdk_frames 关联唯一活动点动；不向原 Bool 停止租约塞入控制元数据。
- last_sdk_target_* 是最后一次已有 SDK move_j 返回时间，不是 CAN 总线帧时间。driver_hold_submitted 是已有保持位置调用返回；driver_gate_closed 表示驱动入口关闭，不表示机械臂已物理停稳。
- Servo 暂停应答及最后一次桥接收到的 Servo 输出分别记录；feedback_standstill 只在原停稳窗口通过后记录。现场人员须独立目视确认。禁止将 service ack 当作停稳。
- 日志异常不应阻挡停止；新增离线测试覆盖时钟字段、应答回调、日志失败隔离和浏览器重试时间不变。
- 离线测试 production/debug 各 532 通过（valve_detector 测试集，包含拆分包模型/接口回归）；并单独核对驱动包与补丁重放。构建与测试明细随新准备包保存。

### 下一轮仅 S 组

| 项目 | 步骤 | 预期 | 实际 | 通过否 |
| --- | --- | --- | --- | --- |
| 启动门禁 | 明确“现场就绪”后 dry-run 再切换；观察至少 60 秒 | 全服务 active、NRestarts=0、无规划 NameError/traceback，effector_type=none | 待执行 | 未验收 |
| S1 松手 | 人员低速短按单轴后松手；记录完整日志并目视确认 | 松手、Web 收到、派发、Servo 应答/最后输出、驱动关门/最后调用、反馈停稳和目视确认可追溯；确有运动才可测停止 | 待执行 | 未验收 |
| S2 失焦 | 人员在安全范围短按后切换焦点 | 输出关闭并真实停稳；旧指令不续跑 | 待执行 | 未验收 |
| S3 断网 | 人员按记录表断开控制链路 | 停止租约生效、真实停稳 | 待执行 | 未验收 |
| S4 停稳互斥 | 停稳确认前尝试新点动 | 拒绝新运动，确认后方可接受 | 待执行 | 未验收 |
| S5 租约 | 按原验收步骤由人员中断心跳 | 原租约阈值内请求停止，记录停稳证据 | 待执行 | 未验收 |

任何一项失败立即执行新准备包的 rollback.sh，恢复 live ddc78c7 + 原 9 个 WIP；不继续 N/H/J。准备阶段不启动真实 planning/Servo/driver；65 秒等价离线启动检查使用假反馈并拦截 ROS launch，不能替代现场稳定性门禁。

已知边界：拆除夹爪后手眼标定仍涉及 gripper_flange，未擅自重映射；本轮只重跑 S 组，不验收视觉作业。

驱动包最终按包目录运行：production/debug 各 134 通过、0 失败、1 跳过（原 copyright TODO）。首轮 /tmp 工作目录导致 lint 误扫，随后修正两行新增日志格式；最终结果以上述包目录复验为准。
