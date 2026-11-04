# 现场验收记录（2026-10-20）

> 当前状态：68a9fdd 的现场验收因规划服务崩溃中止，已回滚到 live。修复代码为 9b1e8e6，已完成离线复验，尚未重新切换或进行运动验收。下文保留各次准备及失败记录。

## 对象与门禁

- 验收源码：独立clone /home/dog/agx_arm_accept_20261020，detached 68a9fddbd22fa34fc70657ff23761cf2e273042f。没有并入WIP，没有放宽任何限速/限位。
- live保护对象：main ddc78c7及当前冻结的9个WIP文件；源码、修改时间、索引指纹见备份live-baseline.json。正式install不替换。
- 当前阶段仅准备，所有现场项目均未执行。必须用户明确回复“现场就绪”，且现场有人守着实体急停，才允许切换服务。
- 现场运动只由操作员通过界面发起；助手只读日志、记录与判定，不自行下发运动指令。
- 碰到异常运动、停不住、越限或服务反复重启：停止验收，操作员按实体急停流程处置，立即执行已准备的rollback.sh，保存日志；不等待新的部署批准。
- 核心7个service及agx-studio.target需active，启动NRestarts=0；两个oneshot模板按需运行，不能为了“全部active”而启动。

## 准备文件

归档：/home/dog/agx_arm_archive/accept-20261020-baseline-ddc78c7/，包含MANIFEST.json、live install原链接/物化快照、unit与drop-in、私密配置、源码/启动脚本、SDK、系统版本和服务状态。
验收私密配置在归档runtime-private/中，位于Git仓库外；production mode、独立web-token、0600凭据及LoadCredential源均与live分离，凭据内容不写入本表。
验收保留boot-home门禁，以waiting状态及软件暂停标记阻止启动自动回位，必须由操作员手动回位。没有配置或访问CAN接口。外部nero_autostart启动脚本/初始位置记录为只读依赖，已备份并固定哈希。
脚本：归档内switch-to-accept.sh、rollback.sh，默认dry-run；实际执行还需--execute --field-ready，但本轮不得执行该模式。
完整dry-run输出分别保存switch-dry-run.txt、rollback-dry-run.txt。PREPARED.json用于固定构建与脚本/配置摘要，漂移时切换拒绝执行。

production访问需保持本地端口：ssh -N -L 8082:127.0.0.1:8082 -L 8083:127.0.0.1:8083 dog@192.168.10.45。使用localhost:8082；不得把现有LAN地址不可访问误判为服务故障。登录使用验收专用token，禁止贴入聊天或日志。

## 停止

| 编号 | 步骤（操作员执行） | 预期 | 实际 | 通过否 |
| --- | --- | --- | --- | --- |
| S1 | 低速按住点动后松手 | 输出/租约关闭，真实关节停稳，不能仅凭ACK判定 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| S2 | 点动时窗口失焦/触控取消/移出 | 释放协议生效，停稳前不允许新运动 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| S3 | 点动时断开控制网络 | 心跳/租约过期触发停止，真实反馈核验停稳 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| S4 | 停止核验期间再次按键 | 新点动被拒绝或按钮禁用，不抢占未停稳运动 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| S5 | 操作员制造控制租约不续期 | 驱动0.2s配置看门狗条件不被绕过；实际停稳另行观察，不承诺硬实时停机时间 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |

## 断连

| 编号 | 步骤（操作员执行） | 预期 | 实际 | 通过否 |
| --- | --- | --- | --- | --- |
| N1 | 让WS不可用后重新按住 | 原持有安全释放；同源HTTP回退可用，认证和Origin仍有效 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| N2 | HTTP按住期间中断心跳 | 按键超时停止，不因页面轮询正常而继续运动 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| N3 | 操作员按批准流程使会话失效并点停止 | 401醒目提示“停止未生效，请使用实体急停”；停止仍需认证 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| N4 | 重新登录/恢复网络 | 不续跑旧seq/方向/回位请求，需要新的操作员动作 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |

## 回位

| 编号 | 步骤（操作员执行） | 预期 | 实际 | 通过否 |
| --- | --- | --- | --- | --- |
| H1 | 底盘离线后点击恢复；分别核对急停/导航条件 | 使用受控凭据重连；急停不可用/触发或导航活动时拒绝回位 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| H2 | 核对记录的初始目标与2度安全余量后手动回位 | 越模型记录拒绝；边界内目标按余量内缩，不擅改记录原值 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| H3 | 已到目标时再次请求回位 | 两次到位核验满足后无需运动，不能把程序退出当实际到位 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| H4 | 回位过程中尝试第二个受管任务 | oneshot/锁与运动互斥生效，不能出现双执行者 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| H5 | 回位中显式取消/模拟反馈过期 | 取消句柄和停止路径生效；任务失败/停止且真实停稳，不自动接着导航或阀门作业 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |

## 点动与限位

| 编号 | 步骤（操作员执行） | 预期 | 实际 | 通过否 |
| --- | --- | --- | --- | --- |
| J1 | 在安全姿态低速逐轴/逐关节按住 | J位置模式跟踪方向正确，租约有效，无异常跳动 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| J2 | 连续多次按住/松开 | 停稳后可再次启动，无旧请求复活或隐性断连 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| J3 | 点动后检查规划落后，再显式准备规划 | 直接Servo不误被MoveIt落后阻断；pending对齐期间禁止新运动 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| J4 | 核对production限速及双模式离线证据 | production100/100，Web10mm/s及10度/s硬上限不放松；脚本固定production，debug现场切换须另行批准，不能把离线结果填成现场通过 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| J5 | 在批准的边界姿态核对自动向内回退 | 余量2度、触发0.25度、回退1度/s；仍为0.002rad准入，其他关节不绕路 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |
| J6 | 用批准的反馈故障测试流程请求启动 | 反馈不正常时拒绝，SDK模式开关不被切换；禁止靠带故障强行运动验证 | 启动门禁失败，已回滚，未执行 | 未验收（阻断） |

## 执行与结论（现场后填写）

切换时间/操作者：待填写。启动状态及NRestarts：待填写。各项日志文件/时间段：待填写。
失败项、日志片段、实体急停见证、是否回滚、回滚后服务/重启计数、最终版本：均待填写。
回滚只恢复unit/配置并启动原live，不复制或覆盖正式install，不merge、不打verified tag；新增文件移动归档，不删除备份。

## 准备状态更新（用户冻结现场后）

用户已确认冻结现场编辑，授权以 ddc78c7＋当前9个WIP＋当前运行环境重新备份。候选保持68a9fdd，未移植ddc78c7或WIP。新备份与回滚脚本位于 accept-20261020-baseline-ddc78c7；旧 accept-20261020 备份和 BLOCKED.json 完整保留，仅作为历史记录，不再使用旧脚本切换。

新备份17项摘要已验证，物化install的1219个文件与现场一致；私密配置和user unit与快照一致。独立目录16包构建成功；新配置离线核验、user unit静态校验、脚本语法和默认dry-run通过。所有现场验收项仍未执行。

本轮仅完成准备。新 PREPARED.json 固定当前基线与脚本摘要；切换前会检查源码/WIP/索引/install/服务PID与启动标识，变化即拒绝。必须等待用户回复“现场就绪”，且操作员守着急停，才执行新目录脚本。旧基线漂移记录见下节，现已通过用户授权的新备份解除新准备流程的阻断，不修改旧归档。

## 历史记录：首次准备因外部基线变化而阻断


首次核对live为95407ac和9个WIP，已按该快照完成备份。最终只读核对发现live已到ddc78c7（Fix XYZ tracking and repeated-stop confirmation），仍有9个WIP；driver/planning/servo/web四个服务PID变化，尽管NRestarts仍0。不能将该计数当作未重启的证明。

本轮没有写live或控制服务；独立16包构建、静态unit校验和dry-run已完成，但不生成PREPARED.json。BLOCKED.json阻止实际切换。验收表全部未执行，不因用户仅回复现场就绪就忽略这次漂移。

需用户决定：冻结并核对新live基线后，另行授权更新备份/回滚基线（候选仍68a9fdd）；或先暂停，由现场协调指定95407ac基线。不得自动回退live、修改WIP或合并新提交。

## 第二步实际结果：验收中止，已回滚

北京时间19:17:27启动切换。前置校验和dry-run通过；脚本初始短窗口检查为active且NRestarts=0，但不足以证明规划启动完成。
随后只读监测发现规划服务activating/auto-restart，NRestarts=5，立即停止验收并于19:18:41执行rollback.sh。回滚前快照的计数见acceptance-result.json，不能用回滚后计数掩盖此前失败。
日志根因：agx_arm_bridge/planning_boot.py:123，main引用self.site，NameError: name 'self' is not defined。完整planning-failure-journal.txt。
回滚退出0。7个服务及target恢复active，随后再次核验各服务NRestarts=0，ExecStart为原live路径（HM原路径在src/hm_motor_control/deploy下）。
原基线检查确认live HEAD、9个WIP内容/mtime及索引未被本轮修改。最终运行原live环境：main ddc78c7＋原9个WIP，不是候选68a9fdd。正式install未覆盖、未merge、未打verified tag。
S1–S5、N1–N4、H1–H5、J1–J6全部因启动失败未验收，不能记为通过或运动功能失败。没有助手发起的运动操作。
本轮只记录，不修代码、不再次切换。新归档BLOCKED.json禁止再次切换，等待修复与重新批准。

## 规划启动修复与离线复验（本轮未重新验收）

- 修复提交：`9b1e8e616d866b527b1aa5e86b1d3e4f15f43665`，`fix(planning): resolve NameError in planning_boot main arm_type arg`。
- 原失败：候选68a9fdd的planning_boot.main使用未定义的self.site；规划服务重启计数升至7，已执行回滚，现场运动验收未开始。
- 修复：Seed创建后保存site=node.site，arm_type及effector_type参数使用该配置；保留反馈停稳核验、销毁节点与关闭rclpy的顺序。
- 同类检查：全仓344个已跟踪Python文件按符号作用域扫描。另发现arm_bridge._configured_gripper_max_mm误标staticmethod却引用self.arm_can_port，现改为绑定实例方法。修复后无同类未绑定self引用；没有改CAN协议、限位、限速或停止策略。
- 新增4项回归：两组site配置执行main至拦截的launch调用，核对arm_type、effector_type、种子文件和清理顺序；完全模拟CAN的夹爪配置端口测试；bridge函数作用域审计。旧68a9fdd回放4项均失败，证明回归能捕获问题。
- 相关定向回归：production/debug各79通过。受影响valve_detector包全量离线回归：production/debug各502通过、0失败、0跳过。
- 验收目录同步到修复提交后，agx_arm_bridge与valve_detector两包colcon构建通过。第一次构建脚本因ROS setup与set -u不兼容而在编译前退出，改为set -eo pipefail后通过，原日志保留。
- 已安装模块复验：从验收install导入实际planning_boot，以假Seed/假rclpy/假exec启动器运行真实main；production/debug各4通过、0失败。没有构造真实ROS节点，没有打开真实CAN，没有执行MoveIt或运动启动。
- 本轮只改productize及独立验收目录；live源码/WIP/索引与冻结基线一致，live服务PID和NRestarts与回滚后快照一致。未switch、未merge、未重启live服务。
- 证据：`/home/dog/agx_arm_archive/accept-20261020-baseline-ddc78c7/planning-fix-9b1e8e6/`。包含构建、测试XML、安装态测试和verification-summary.json。
- 四类现场项目仍为未验收。建议先按新HEAD重新准备候选与基线摘要，并加强启动稳定性门禁（不能只凭短暂active判定），再申请新的“现场就绪”。本轮不修改或执行切换脚本；旧PREPARED/plan仍指向68a9fdd且BLOCKED.json保留，不能直接复用。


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
