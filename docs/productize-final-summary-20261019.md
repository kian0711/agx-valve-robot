# agx_arm_ws 产品化最终总结（20261019）

> 文件日期按用户指定保留为 20261019；整理日期为北京时间 2026-10-20。
> 对象：dog@192.168.10.45，hostname=nvidia，Ubuntu 22.04 / ROS 2 Humble。
> 统计对象：/home/dog/agx_arm_ws_productize，productize 提交 7243a78；本次仅新增本总结文档。
> 比较基线：8a3f54b（baseline-20261019）。总结不执行部署、merge、服务重启或 CAN/电机操作。

## 1. 各 Phase 内容与提交

代码和文档整改已收尾；下文将尚未执行的环境验证、现场验收和部署单独列出。
任务书只定义 Phase 0～9，没有 Phase 10。

| Phase | 完成内容 | 对应提交 |
| --- | --- | --- |
| 0（背景） | 建立工作空间根仓库、main 基线和独立 productize；保存实际 unit、安装包差异；归档备份 | 8a3f54b、f97f7d9、2497268、e12f3b5、2123028 |
| 0.5 | 统一模式读取、CLI、production 模板、权限/属主/降级规则；HM 仅配置日志；异常与 ImportError 兜底 INFO | 33897f5、c0bc55e、4aa03dd；复审修正 a58618c |
| 1 | HTTP/WS 按模式绑定、令牌/会话/Origin、审计、只读诊断、横幅、浏览器密码清理、凭据读取、Wi-Fi 权限报告 | 7c0d7c0、b26d91d、e2fe78a、0d06473、b810a84 |
| 1 复审 | ROS 模式异常不阻断启动；滑动会话、停止 401 警示、登录失败限流/审计；手工 token 初始化、状态客户端 Bearer；保留 installed 底盘限位守护 | 511c841、ee38404、a6a9a0b、8185cd6、6f715e8 |
| 2 | deploy 统一启动源、公共环境、HM 从 install 运行、boot-stage 归档、已批准速度策略、手工文件安装入口 | f0a49a1 |
| 3 | 依赖/测试依赖、包元数据、CHANGELOG、HM 资源安装；websockets asyncio 迁移 | d61e541 |
| 4 | 23 个模块、112 处异常处理补上下文日志；ROS 日志桥、模式级别与独立安全 ERROR 通道 | 2dbfee8 |
| 5 | paths/site/标定集中化；ROS 参数与默认值兼容；HM USB 身份、通道隔离校验保留 | c0dbcb1 |
| 6 | Web 仅 systemd 启动；后台运动改用受白名单约束的 oneshot、独立实例、互斥锁、取消/状态适配 | a4095f4 |
| 7.1 | 提取 33 个静态片段；32 份页面/片段渲染摘要对比 | a2b5315 |
| 7.2～7.7 | 逐包迁移 common、perception、arm、chassis、workflow、web；保留旧入口和模块别名 | c4c9a7d、eee3297、2d7ad6b、796235a、9f35ce1、b2d24d3 |
| 8.1 | Servo/示教守护独立测试，两个模式各 65 项 | c4ce66c |
| 8.2 | 固定官方上游、本地 fork/补丁分支、补丁重放及 URDF 差异核对 | 3300a6d |
| 9 | pytest/colcon 接入、离线隔离、双模式矩阵、覆盖率、GitHub Actions；修复旧测试与 lint；同步第四份驱动补丁 | ba8f0b9 |
| 9.1 | 补模式/交付说明，修正模板显式 null 速度问题，增加两项模板回归 | c8a809a |
| 9.2 | SDK 全源码溯源，CI 固定到与现场 236 个源码/类型文件一致的官方历史提交 841a625；补限位分层报告 | 582119c |
| 9.3 | 记录用户决定：暂无厂家资料，保留现有限位，列为待验收项 | 7243a78 |

本地驱动 fork 位于 /home/dog/agx_arm_archive/2026-10-19/phase8/agx_arm_ros_fork.git。
upstream-ros2 固定 cf618ec；补丁分支 productize-agx-driver 在第四份补丁后为 067dca2。
这是本地维护方案，未创建/推送 GitHub fork。

## 2. 相对 8a3f54b 的主要差异与目录变化

### 2.1 比较口径

8a3f54b → 7243a78 共 36 个提交；Git 统计为 393 个变更文件、20042 行新增、28410 行删除。
按 Git 默认重命名检测：新增 230、修改 91、删除 53、重命名 19；这些计数不等于物理删除备份，归档移动和拆包都会产生 Git 删除/重命名。

2026-10-20 只读核对时，运行目录 /home/dog/agx_arm_ws 的 main 已到 ecd4e3f，工作区干净。
它在基线后另有 8e98b49、6550054、87b9d8d、733465f、23b45b0、ecd4e3f 六条现场调试提交，涉及点动、底盘重连和回位核验。
这些提交未包含在 7243a78 中。本总结按用户指定的 8a3f54b 比较，不把它冒充当前 main；后续部署前必须审查两条开发线的兼容性，本次不合并。

### 2.2 行为变化

- production Web/WS 改为 127.0.0.1:8082/8083；debug 可按显式 Origin 白名单开放局域网。HM 8094 始终仅本机。
- 两种模式都强制认证与审计；Cookie 滑动续期，到期提醒；停止请求 401 明示“停止未生效，请使用实体急停”，停止不免认证。
- production 关闭诊断与 Wi-Fi 修改；debug 认证后提供规定能力。浏览器不再持久化底盘密码。
- driver 百分比默认/硬上限均为用户批准的 100；Web 平移 10 mm/s，旋转/关节/回放角速度 10°/s。调试模式不提高这些硬上限。
- Web 运行入口、后台准备/回位改由 systemd 管理；模式、路径、站点、凭据和资源有统一实现。
- SDK/URDF/Servo/示教/HM 的安全条件不因 debug 而放宽；5% 的旧准备流程速度保留，不能把 driver=100 理解为所有动作都按满速执行。

### 2.3 当前结构

```text
agx_arm_ws_productize/
├─ deploy/
│  ├─ boot/                 # 规范启动器及 env.sh
│  ├─ systemd/user/         # 核心 unit、drop-in、两个 oneshot 模板
│  ├─ systemd/system/       # 系统级单元快照，不自动安装
│  ├─ config/               # mode 模板、limits、site 的维护源
│  └─ install.sh            # 手工文件安装/token 入口，不操作服务
├─ boot/                    # 候选中的兼容转发入口
├─ src/agx_arm_ros/src/
│  ├─ agx_studio_common/    # 模式、路径、凭据、日志/审计、限值、站点
│  ├─ valve_perception/     # 检测、坐标、标定和资源
│  ├─ agx_arm_bridge/       # 机械臂、几何、速度、限位和规划
│  ├─ agx_chassis_bridge/   # 底盘状态、定位、方向
│  ├─ agx_task_workflow/    # 作业、回位、oneshot worker
│  ├─ agx_studio_web/       # Web 宿主、WebArm、UI/静态资源
│  ├─ valve_detector/      # 58 个模块别名、五个旧入口及兼容资源
│  ├─ hm_motor_control/
│  └─ agx_arm_ctrl/、agx_arm_msgs/、agx_arm_description/、agx_arm_moveit/
├─ src/OrbbecSDK_ROS2/、src/hrsnav/、src/fmindos_sdk/ # 已纳入版本管理
├─ patches/agx_arm_ctrl/   # 四份补丁、series、上游与 URDF 核对证据
├─ test_support/、ci/、.github/workflows/
└─ docs/、WORKSPACE_MAP.md
```

limits/site/mode 模板最终从 deploy/config 安装到 install/agx_studio_common/share/agx_studio_common/config；标定和检测配置归 valve_perception。
静态资源经 data_files 安装；旧 valve_detector、valve_web、planning_boot、agx-mode、agx-oneshot 入口保留。
boot-stage 仅在 productize 归档；备份与缓存移到工作空间外，运行数据不移动。正式 build/install 未被本轮整改写入。

## 3. 测试结果、失败与覆盖边界

### 3.1 最终结果（每个模式）

以下取自 limit-review/final-verification.json 和 reports/*/summary.json；最后一次完整测试对应 582119c 前的内容，后续 7243a78 只改文档。
本次总结不重新构建或执行测试。

| 包 | production：通过/失败/跳过 | debug：通过/失败/跳过 | 收集数/模式 |
| --- | ---: | ---: | ---: |
| valve_detector | 471 / 0 / 0 | 471 / 0 / 0 | 471 |
| hm_motor_control | 85 / 0 / 0 | 85 / 0 / 0 | 85 |
| agx_arm_ctrl | 134 / 0 / 1 | 134 / 0 / 1 | 135 |
| 合计 | 690 / 0 / 1 | 690 / 0 / 1 | 691 |

六个新包全部构建通过，业务用例仍由上面三个测试包导入新实现执行，没有独立的逐包通过/失败计数。
agx_arm_msgs、agx_arm_description、agx_arm_moveit 构建通过；本轮 CMake 使用 BUILD_TESTING=OFF，未执行它们的上游通用测试。
因此“12 包构建通过”不等于“12 包都有独立测试全部通过”。两个模式合计执行 1382 个用例实例，1380 通过、0 失败、2 跳过。

整体语句与分支合计覆盖率为 41.31%；servo_guard 99.01%、teach_guard 100%、HM controller 78.55%、common/mode 93.38%。
守护覆盖率较高不能替代整机安全或实时时序验证。最终两个模式的隔离拒绝记录均为 0。

### 3.2 历史六项失败的处理

| 历史失败 | 原因与处理 | 最终状态 |
| --- | --- | --- |
| unsafe_start_rejected[-1.75] | 旧测试把几何目标计算当成执行准入；改用真正的完整轨迹验证入口断言拒绝 | 已通过 |
| detour_rejected | 旧夹具只有两关节，不满足完整七关节校验约定；改为七关节并保留绕路拒绝断言，另测不完整反馈拒绝 | 已通过 |
| automatic_retreat_waits_for_stability_and_runs_once | 旧时钟按调用次数跳变，未模拟 0.35 s 稳定窗口，执行状态夹具不完整；改为可控时钟和完整状态 | 已通过 |
| lost_heartbeat_is_not_execution_timeout | 后台回位不依赖浏览器心跳；旧夹具缺少新鲜反馈/状态。分别验证后台执行、反馈过期和期限超时 | 已通过 |
| agx_arm_ctrl/test_flake8 | 原有 297 条规范问题；格式、无用导入和排版修正，执行 AST 复核 | 已通过 |
| agx_arm_ctrl/test_pep257 | 文档字符串规范问题；修正文档字符串 | 已通过 |

当前没有遗留的业务测试失败。仍跳过上游原有 test_copyright，原因是版权头尚未完整补齐；没有把它算作通过。

### 3.3 历史总量（通过/失败/跳过）

Phase 0 为 227/6/1；Phase 0.5 复审为 282/6/1；Phase 1 复审为 353/6/1；
Phase 2 为 391/6/1；Phase 3 为 398/6/1；Phase 4 为 406/6/1；Phase 5 为 420/6/1；
Phase 6 为 452/6/1；Phase 7 为 521/6/1；Phase 8 为 651/6/1；
Phase 9 初版每模式为 688/0/1，补模板测试后每模式为 690/0/1。各阶段的日期报告保留当时结果，不能当作当前仍有六项失败。

### 3.4 尚未通过的环境/现场检查

- rosdep check 曾因数据库未初始化而失败；尝试 /tmp 缓存更新又遭网络连接重置，未获得完整 rosdep 验收结果。
- GitHub Actions 配置已存在；nvidia 无 Docker/Podman 等可用容器工具，ros:humble 容器和托管流水线未实际运行。
- 硬件测试、真实监听/停止链路、SDK 中断时序和各阶段真机回归未执行。
- Phase 5 的一次旧夹具写 live 回位日志尝试被审计钩子在写入前阻断；夹具已修复。历史 91 字节拒绝记录保留，不清空来伪造“从未拦截”。

## 4. 任务书逐项完成情况

“已实现/已验证”指候选代码、文档或离线证据；不自动表示实机生效。

| 任务书条目 | 状态及说明 |
| --- | --- |
| 0.1 基线/仓库/分支 | 已完成。根仓库、baseline tag、独立工作树；三个 vendor 目录纳入。无自动 merge。 |
| 0.2 实际 unit 快照 | 已完成。保存 15 份 unit/drop-in 与 installed 差异证据；原 unit 当时未改。 |
| 0.3 备份/缓存归档 | 已完成。归档清单和哈希保留；运行日志不移动，未物理删除备份。 |
| 0.5；运行模式2.1 唯一读取 | 已实现。公共 mode、CLI、production 模板、权限/属主、AGX_MODE 只降级、启动快照；真实首次初始化未执行。 |
| 运行模式2.2 差异 | 已实现并离线验证绑定/认证/诊断/日志/横幅等；真实双模式服务验收未执行。 |
| 运行模式2.3 不可绕过守护 | 两模式单测、静态审查及守护对比已做；无 mode 绕过，物理停止回路未验证。 |
| 运行模式2.4 验收 | 相关解析/权限、诊断、越界速度离线测试通过；日志初始化按复审要求容错，实际速度使用仍严格拒绝非法值。 |
| 1.1 绑定/WS 参数 | 已实现和临时端口测试；真实 8082/8083 监听验收未执行。 |
| 1.2 认证/Origin/HM/断连停止 | 已实现，Bearer/Cookie、Origin、HM 代理与假对象断连停止测试通过；握手失败的返回方式见偏差清单。 |
| 1.3 审计 | 已实现 JSON 轮转、受控参数和敏感信息过滤；心跳不逐条记录。日志归档不自动删除，需容量管理。 |
| 1.4 只读诊断 | 已实现并验证 production 404、debug 认证、unit 白名单与最多 500 行。 |
| 1.5 横幅/启动警告 | 已实现并离线验证；未真实启动候选 Web。 |
| 1.6 浏览器密码 | 已移除持久化密码，旧值迁移清理；后端保持会话；前端 VM 检查通过。 |
| 1.7 凭据 | 统一读取器和权限测试完成；systemd 249 user LoadCredential 用假数据探针成功；真实凭据迁移未执行。 |
| 1.8 sudo/Wi-Fi | 审查报告完成，修改接口限定 debug+认证；没有更改 sudoers/helper，也没有切网。 |
| 2.1 启动统一（要求1～6） | deploy 唯一源、公共 env、HM install 入口、兼容 boot、boot-stage 归档、目录说明完成；安装器不重载/重启服务。 |
| 2.2 速度（要求1～3） | 已批准 100/100 与 Web 10/10/10/10，安装路径读取、输入与 worker 复核完成；模型守护保留。 |
| 3.1 依赖 | 声明及版本记录完成，CI SDK 来源已固定；rosdep 无缺失验收尚未通过。 |
| 3.2 元数据 | 自研 kian/BSD-3-Clause、描述和 CHANGELOG 完成；上游维护者/许可证遗留已登记，没有编造。 |
| 3.3 安装规则 | HM 7 个辅助文件、配置和 CHANGELOG 安装到 /tmp 后核验；最终配置所有权随拆包转到 common/perception。 |
| 3.4 websockets | asyncio/单参数 handler 迁移完成，保留原大小与 ping 参数；临时 HTTP/WS 测试通过。 |
| 4 日志/异常 | 上下文日志、模式级别、独立安全 ERROR、失败兜底及控制流审查完成；真实 journal 日志量待验收。 |
| 5.1 路径 | paths 统一并验证默认值和环境覆盖；未迁移/覆盖真实私密文件。 |
| 5.2 站点/标定/限值 | site、ROS 参数、标定精度、HM 身份隔离测试完成；相机、手眼 TF、底盘连接实际验收未执行。 |
| 6 要求1～4 | 手工 Web 拒绝、oneshot、参数列表、认证/审计已实现；全部运动/服务执行测试为 mock，未实际触发单元。 |
| 7 要求1 | 33 份静态片段、32 份渲染摘要与安装资源核验完成。 |
| 7 要求2 | 六包逐次提交、58 个模块别名和五个旧入口完成，六包依赖无环；真实 unit 未激活。 |
| 7 要求3 | 迁移函数体/控制逻辑审查完成；大模块仍存在，未把每个大文件继续细拆。 |
| 8 要求1～4 | 官方基线、本地 fork、四份补丁重放、守护独立测试完成；URDF 差异已核实，未找到现场模型精确来源。 |
| 9 要求1 | pytest/pytest-cov 依赖与 colcon 发现完成，三个应用测试包实际执行通过。 |
| 9 要求2 | 静态引用审查、假对象、临时回环端口、审计钩子和 hardware 排除完成。 |
| 9 要求3 | Servo/示教、HM 0.8 s/80°C/归属/confirmed、模式安全分支测试完成。 |
| 9 要求4 | 两个独立进程/CI job 的生产和调试矩阵完成；unittest 不直接使用 pytest 参数化，见偏差。 |
| 9 要求5 | XML/JSON/HTML 覆盖率报告完成，安装副本映射回源码避免重复统计。 |
| 9 要求6 | GitHub Actions 的 ros:humble、rosdep、build/test 配置已提交；容器与托管运行未执行。 |
| 全局3.1～3.3 | 运动禁令、独立 /tmp 构建、备份保留、凭据不入 Git 按各阶段证据执行；部分提交标题未严格写 N.M。 |
| 全局3.4及各 Phase 合并条件 | 离线证据已汇总；用户真机验收、授权 merge 和 phase-N-verified tag 未完成，未擅自执行。 |
| 全局3.5/附录A | 已确认的仓库、凭据、模式、速度、元数据、拆包、fork、CI 等决策已落实；剩余决策见第5节。 |
| 第5节交付物 | 仓库/归档/deploy/公共模块/依赖/安全与模式文档/目录图/补丁/CI/验收清单均存在；verified tag 不存在。 |

### 4.1 未完成或偏离原文字面要求的事项

1. **真实部署与验收未执行**：各阶段要求的真实监听、相机、日志、底盘、点动、示教与停止链路检查仍待用户完成；没有 verified tag。
2. **环境验收未完成**：rosdep check 未通过；Docker/托管 CI 未运行。本机使用已有 ROS/第三方环境通过测试，不能据此声称全新环境可安装。
3. **依赖/上游元数据遗留**：agx_arm_ctrl、agx_arm_msgs、agx_arm_moveit 保留 root@todo.todo；moveit 仍为 BSD 泛称，description 包仍有 TODO: License declaration。按任务书允许登记，没有猜测许可。
4. **原“debug 越界即节点启动失败”按复审要求调整**：日志初始化非严格，异常 INFO 兜底；真正使用速度及 CLI 的严格检查仍拒绝非法速度。这是用户明确要求的修正。
5. **模板不再写 speed_percent:null**：严格消费者把显式 null 当非法；模板用注释数值示例，省略该键表示继承。没有放宽 null 拒绝逻辑。
6. **systemd 凭据源未加密**：本机 249 的 user LoadCredential 已用假数据实测；按用户选择使用仓库外 0600 明文源与系统交付文件，不使用 LoadCredentialEncrypted/systemd-creds 加密，也不宣称“无明文”。
7. **WS 认证拒绝的时机**：升级前返回 HTTP 401/403，没有尚未建立连接的 WS close frame；升级后仍有 4401 防御处理。与任务书要求握手失败直接 close 4401 的字面形式不同。
8. **拆包未完成文件级细拆**：按职责迁到六包，但 arm_bridge.py 1119 行、web_camera_valve.py 776 行、dog_ops_workflow.py 856 行仍是大模块；函数逻辑保留，不宣称每个大文件已拆成小文件。
9. **上游获取方式与 fork 范围**：直连 Git 失败后采用官方 REST 与 Git 对象哈希校验，再 fetch 本地验证镜像；只有精确浅快照，不是完整官方 Git 历史。fork 在本地，没有远端发布。URDF 是部分导出，不是干净子模块。
10. **矩阵实现与测试范围**：普通 pytest 函数 fixture 参数化；unittest 用两个独立进程覆盖。六新包用例仍从旧测试包组织；CMake 通用测试关闭，版权检查原有跳过保留。
11. **安全文件格式变化**：Phase 8 保持守护源码原样；Phase 9 为通过 lint 做格式/文档修正，文件 hash 有变化。AST 证据说明执行逻辑未变，另同步第四份补丁，没有把“文件字节不变”沿用为当前结论。
12. **Web 并非绝对零子进程**：移除了自行拉起 ROS/运动脚本的分支；白名单 systemctl、既有 Wi-Fi/图像辅助仍以参数列表调用。外部 ~/nero_autostart/startup.py 未整体改写。
13. **提交标题与资源路径**：部分提交用 [Phase N] 而非严格 [Phase N.M]；拆包后配置所有权迁到 common/perception，旧 grep 路径与断言改为真实实现属主。历史提交未重写。
14. **“保守速度10”候选未采用**：用户明确批准百分比100/硬上限100；Web 固定上限采用10。缓存也保留归档而非直接删除。以上是已批准选择，不是隐藏的默认值变更。

## 5. 已知问题、风险和用户决策

### 5.1 已明确的决定

- 工作空间根仓库、独立 productize；三个 vendor 目录纳入；备份只归档，运行记录不移动。
- 模式首次由未来部署脚本创建 production；服务 Restart 保持原策略。
- A：systemd user 凭据；未设置凭据目录变量时可用仓库外 0600 JSON 过渡。目录变量存在但交付无效时不静默回退。
- Wi-Fi 修改仅 debug+认证；Web 仅 systemd；六包拆分；官方驱动本地 fork；GitHub Actions。
- 自研维护者 kian / pengyu9711@163.com、BSD-3-Clause；driver100/100，Web10mm/s与10°/s。
- 用户暂无厂家 J6 资料，明确保留现有限位并列为验收项；这项决定不代表硬件范围已验证。

### 5.2 尚需处理或决定

1. **今天 main 的调试改动如何纳入候选**：先审查六条新提交及兼容性，再决定同步方案和最终待验收 SHA。本次不做 merge/rebase。
2. **部署目标和窗口**：选独立发布前缀或正式 install 替换，确认持久化数据/日志映射、现场人员、回滚材料与具体服务操作。不能覆盖今天的调试成果。
3. **CI 环境**：提供可运行容器的测试环境，或之后明确批准推送到指定 GitHub 仓库并运行；当前没有实际平台成功结果。
4. **J6/模型依据**：现场 URDF 与正式安装相同，上限0.95rad；现场 SDK0.959932rad。候选 Servo 交集加0.002rad余量后上限0.948rad。厂家/型号/固件依据仍缺失，保持现值。
5. **SDK 来源已收窄**：236 个 Python/类型文件与官方841a625完全一致、安装 RECORD 一致。较新同为1.0.0的d90e234常量不同，CI现已对齐历史版本；源码匹配不等于证明硬件允许范围或原安装过程。
6. **停止与中断的真实行为**：Web 启动会关联 CAN，按运动关联服务对待。oneshot 取消、SIGINT/超时、Web退出、后台回位与实际停稳需现场验收，不能拿在线设备制造过期会话来替代假对象测试。
7. **认证与网络**：debug LAN 仍是HTTP，未部署TLS；SSH隧道来源会影响IP审计/限流。部署前核对实际Origin和访问方式。认证停止仍可能因过期被拒绝，应按清单验证重新登录提示和实体急停链路。
8. **权限与留存**：dog 的宽 sudo 权限未收敛，Wi-Fi helper 仅审阅未整改；凭据源仍是受权限保护的明文；审计保留历史不自动删除，需要磁盘容量与保留策略。
9. **质量边界**：整体覆盖率41.31%，版权检查跳过、上游元数据和大模块维护问题尚在；消息/模型/相机驱动等未完成全量整机回归。

已确认项不重复要求决定；未完成的现场/环境验收继续保留，不能自动变成通过。

## 6. nvidia 部署与回滚步骤草案（本次不执行）

本节是后续审批用草案。所有命令仅作为文档内容；本次没有运行安装器、重载或重启服务。

### 6.1 部署前准备

1. 先确认最终候选 SHA 与今天 main 的调试提交如何兼容，评审差异；不要直接用旧候选覆盖当前 main 或正式 install。
2. 选择持久部署位置。推荐独立候选发布目录，使旧 unit 在切换前仍指向旧前缀；若选择替换正式 install，必须单独批准维护窗口和停止/恢复顺序。
3. 发布目录必须包含完整安装依赖链、deploy/boot/config、需要的 src/hrsnav 辅助脚本，并明确 AGX_WS、状态/照片/记录与日志的映射。不能只复制六个新包，也不能把 /tmp 测试前缀直接作为持久部署。
4. 在工作空间外建立私有备份目录和清单，保存当前源码提交、完整 install、boot/deploy、实际 user/system unit及drop-in、私密配置的权限/属主和加密受控备份。对每个目标记录原先存在/不存在和 SHA256；凭据内容不得输出到聊天或普通日志。
5. 新候选仍先在全新 /tmp 前缀构建，使用已固定 SDK 来源及相容 websockets 等依赖；根 requirements.txt 是现场版本记录，不是已证明可直接安装的一键清单；pyAgxArm 应用已验证的841a625来源和哈希。解决 rosdep/容器复现后，再由用户批准搬入持久目录。
6. 确认没有点动、后台回位、阀门流程或底盘任务，并由现场人员确认实体急停和运动区域。Restart=always 的服务可能自行恢复，不能边运行边覆盖它加载的 install。

### 6.2 web-token 与 mode.yaml

经后续批准，dog 用户手工初始化 token 的入口：

```bash
bash /home/dog/agx_arm_ws_productize/deploy/install.sh --init-web-token
```

该命令使用 secrets.token_urlsafe(32)，只新建 ~/.config/agx-studio/web-token，0600、运行用户属主；已有文件不覆盖、不打印 token。
若采用 AGX_STUDIO_CONFIG_DIR 自定义目录，需核对初始化路径；独立 token 入口默认写标准目录，不应假设它自动跟随该变量。

文件安装草案（必须先把占位目录换成批准的部署目录，且该目录已有完整候选 install）：

```bash
bash /home/dog/agx_arm_ws_productize/deploy/install.sh --install --workspace "/替换为已批准的部署目录"
```

安装器检查入口、六包注册资源、限值/站点/标定文件后，复制 deploy 文件及 user unit，并保存被覆盖文件到 deployment-archive/时间戳/MANIFEST.json。
它不构建 install、不安装系统级 CAN unit、不执行 systemctl。该清单也不替代前述完整 install/私密配置备份；它不是事务式一键发布。
标准私密目录要求当前属主与0700。mode.yaml/web-token 要求0600、普通文件、非符号链接；已有文件保留。
首次 mode.yaml 由安装器以 production 创建：

```yaml
mode: production
```

未来需要 debug 时由用户备份并编辑现有 mode.yaml；不填写 speed_percent 键即继承100，不写 null。AGX_MODE=production 可降级，不能通过 AGX_MODE=debug 提升产品配置。
配置只在启动读取，修改文件不等于服务已经切换。

### 6.3 LoadCredential

历史验证：systemd 249.11 user 单元支持 LoadCredential，已用 /tmp 假数据实测；本草案不使用加密凭据接口。
后续由用户在仓库外准备 /home/dog/.config/agx-studio/credentials/chassis.json，目录0700、文件0600、属主dog，字段为 username/password；用安全编辑器填入，不把真实值放命令行或文档。

在选定的 agx-web.service 用户 drop-in 中配置：

```ini
[Service]
LoadCredential=agx-chassis:%h/.config/agx-studio/credentials/chassis.json
```

应用统一从 $CREDENTIALS_DIRECTORY/agx-chassis 读取；交付文件允许0400/0600并检查当前属主。
独立 unit 若需要凭据，必须配置自己的 LoadCredential，不会自动继承 Web unit 的目录。
变量未设置时可过渡读取仓库外原 boot-home.json；变量已设置但凭据无效则拒绝，不静默回退。
原 boot-home.json 不在本轮迁移或删除；后续迁移也不能丢失其中运行配置。

### 6.4 systemd 激活与人工验收

1. 审核实际 user unit 的 WorkingDirectory、ExecStart、drop-in、依赖和批准的发布目录；保留 fw_version、driver 归位等待循环及原 Restart 策略。
2. 确认 agx-prepare-planning@ 与 agx-return-initial-pose@ 两个新模板只按需运行，不加开机启用。系统级 hm-can1、hm-can-routing、nero-initial-position 快照不自动安装。
3. 静态 unit 校验后，在单独批准的现场窗口由用户执行 daemon-reload，并逐项确认需要停止/启动/重启哪些服务。包括 agx-web 在内的运动关联服务均按运动类管理。本总结不给出“一次重启全部服务”的自动化脚本。
4. production 访问保持相同本地端口：

```bash
ssh -L 8082:127.0.0.1:8082 -L 8083:127.0.0.1:8083 dog@192.168.10.45
```

访问 http://localhost:8082 或 http://127.0.0.1:8082；不能改用18082来绕过端口占用，否则Origin不匹配。
5. 用户核对令牌登录、凭据交付、production/debug监听/横幅/日志、诊断/Wi-Fi边界、HM代理、底盘会话，以及点动松手/失焦/断网、停止401、后台回位取消、看门狗、限位与示教退出。
6. 将结果、操作者、时间、候选SHA和异常记录到验收清单。验收通过并再次明确批准后，才讨论 merge 和 phase-N-verified 标签。

### 6.5 回滚草案

1. 触发停止不确定或异常时，现场人员按既有实体急停流程处理，终止验收并保留日志。真正停稳与服务操作由已授权现场人员完成。
2. 回滚前先把失败候选的源码标识、配置、unit、日志和安装产物复制/移动到新的归档，保留清单；不要删除旧备份或使用 git reset --hard 清理现场。
3. 若采用独立发布目录，将实际 unit/drop-in 恢复到部署前保存的旧前缀；若替换正式install，则在批准窗口恢复完整旧install及配套boot/deploy，不能混用旧代码与新资源。
4. 按清单恢复原私密配置、属主、权限和旧unit/drop-in。对部署前不存在的新模板/drop-in/mode/token，移动到私有回滚归档，避免残留覆盖旧配置；不盲目删除。
5. 安装器的 deployment-archive 只覆盖其复制过的文件；完整install、凭据、手工drop-in及“原本不存在”的目标，必须依赖部署前的额外清单回滚。
6. 由用户在现场再次审核重载/重启顺序，核对版本、监听、凭据、日志、后台任务与实际反馈。只打开网页不能证明回滚完整或运动安全。
7. 回退旧 Web 可能恢复旧版对外监听/认证行为，恢复服务前须核对网络隔离和访问方式。回滚完成后保留失败证据，不把失败候选合入main。

## 7. 证据索引与本次交付范围

- 阶段记录：docs/phase0-20261019.md、phase05-20261019.md、phase1～8-20261019.md、docs/phase9/README.md。
- 使用说明与门禁：docs/modes.md、security.md、delivery-status.md、phase1-deployment-checklist.md、phase9/hardware-acceptance.md。
- SDK/限位：docs/limit-provenance-review.md、patches/agx_arm_ctrl/ 的上游/补丁/URDF报告。
- 归档根：/home/dog/agx_arm_archive/2026-10-19/；原始备份清单 MANIFEST.txt。
- Phase 2：phase2/MANIFEST.jsonl；Phase 7/8/9：对应目录 MANIFEST.json；交付收尾：phase9-closeout/MANIFEST.json。
- 最终SDK对齐测试、236文件比对、12项纯位置用例及报告：limit-review/MANIFEST.json、final-verification.json、reports/production/、reports/debug/。
- 测试原始报告含JUnit、coverage XML/JSON/HTML；当前数据取自历史证据，本次没有重新执行测试。

本次只新增并提交 docs/productize-final-summary-20261019.md。未部署、未merge、未重启服务、未触碰CAN/电机，也未修改真实凭据/模式/限位。
文档提交号以交付消息和 git log -1 为准，正文不自引用其尚未生成的提交哈希。
