# 任务书交付核对与后续验收

## 当前范围

任务书 agx_arm_ws_codex_tasks.md 只定义 Phase 0～9，没有 Phase 10。
全部开发仅在远端 dog@192.168.10.45 的 /home/dog/agx_arm_ws_productize、productize 分支。
运行 /home/dog/agx_arm_ws 仍为 main 基线 8a3f54b，baseline-20261019 标签保留。
本记录是代码与文档交付核对，不表示部署、GitHub 托管 CI 或用户真机验收完成。

## 交付物对照

| 任务书交付物 | 位置与状态 |
| --- | --- |
| Git 基线与开发分支 | main/productize；仅 baseline tag，尚无 phase-N-verified |
| 原始备份归档 | /home/dog/agx_arm_archive/2026-10-19/MANIFEST.txt；未删除备份 |
| 服务/启动/模式/限值配置 | deploy/systemd、deploy/boot、deploy/config；仅候选源码 |
| 手工部署入口 | deploy/install.sh、install_files.py；备份覆盖目标、不自动操作服务；实机未执行 |
| 共享策略和凭据 | agx_studio_common 中 mode/paths/credentials/web_security 等模块 |
| 包元数据和依赖 | 各 package.xml/setup.py/CHANGELOG.rst；根 requirements 是现场版本记录 |
| 可获取的 CI 依赖 | ci/requirements.txt；官方 SDK commit/hash 固定，仅用于候选测试 |
| 安全说明 | docs/security.md、phase1-deployment-checklist.md |
| 模式与切换说明 | docs/modes.md（交付核对时补齐） |
| 工作空间地图 | WORKSPACE_MAP.md；已同步六包、补丁、CI 与报告目录 |
| 驱动与模型证据 | patches/agx_arm_ctrl 四份补丁、upstream.json、URDF 差异；本地 fork，未推送 |
| 测试/CI | test_support、ci、.github/workflows/ros-humble-offline.yml |
| 阶段记录 | docs/phase0、phase05、phase1～8 日期记录，以及 docs/phase9/ |
| 人工验收清单 | docs/phase9/hardware-acceptance.md，尚未签核 |

各阶段的日期记录是当时快照。例如 Phase 0.5 的“尚无限值”与 Phase 1 的“6 项失败”不能当作当前状态。
当前配置与测试以 modes.md、phase9/README.md、本次收尾证据为准；不重写历史证据。

## 已确认的决策

- 独立 productize 工作树，运行 main 不动；只能归档备份，不能删除。
- 局域网 Web 仅在 debug 模式开放且必须认证；production 只回环监听，使用相同本地端口的 SSH 隧道。
- 真实 mode 初次由未来部署脚本创建 production；既有配置不覆盖。
- systemd 249 user LoadCredential 用假数据验证；凭据源仓库外、运行用户属主、0600，不使用加密凭据功能。
- Wi-Fi 修改接口仅 debug；sudoers 本轮没有调整。
- 以现场 boot/user unit 为基准整理 deploy；保留现有 Restart 策略，只归档 productize 的 boot-stage。
- 驱动百分比和硬上限均 100；Web 平移 10 mm/s，旋转/关节/示教回放均 10°/s。
- 自研包 kian / pengyu9711@163.com、BSD-3-Clause；不编造上游许可或维护者。
- Web 仅 systemd 启动；后台运动交给受白名单约束的 oneshot，不在本轮触发。
- 六包拆分、兼容入口保留；官方驱动选择本地 fork/补丁分支；CI 选择 GitHub Actions。

## 本次收尾修正

补齐 modes.md，更新仍含早期状态的部署清单与工作空间地图。
模板原 speed_percent: null 会被实际速度消费者拒绝；保留拒绝规则，将模板改成注释数值示例。
新增 production/debug 模板测试，证明不填写覆盖值时继承已批准的生产速度；没有修改速度解析器或运动逻辑。
收尾构建/测试只在 /tmp/agx_phase9_closeout，使用先前 /tmp 中固定的官方 SDK，不替换现场 SDK。

Phase 9 原提交 ba8f0b9：两个模式各 689 项、0 失败/错误、1 项上游版权检查跳过。
收尾新增模板测试后的实际计数与覆盖率在下方结果和归档 final-verification.json 中记录。

## 尚未完成的验收

1. 实机没有 Docker；ros:humble 容器和全新 rosdep 安装未本地执行，GitHub 工作流未推送/触发。
2. CI 配置和人工 hardware 清单待用户审查，所有阶段真机回归尚未签核。
3. 真实 token/mode/底盘凭据迁移、正式 install/unit 激活和服务重启未执行。
4. URDF 与硬件限位依据仍需审阅：Nero J6 的 URDF 上限为 0.95 rad、现场 SDK 0.959932 rad，较新官方 SDK 为 0.872665 rad。
   后续只读复核已找到与现场 236 个源码/类型文件一致的官方 SDK 提交 841a625；CI 已对齐这个历史版本，详见 limit-provenance-review.md。
   不能通过更新子模块、SDK 或重置模型自动消除差异；本轮保持现场值原样。
5. 部署、物理运动验收、main 合并和 phase-N-verified 标签均需后续单独明确批准。

本次没有新增未决【需确认】；以上既有验收门禁不因“继续”自动视为完成。
若后续新增开发范围，应单独定义；不擅自命名或开始 Phase 10。

## 证据索引

- Phase 0：/home/dog/agx_arm_archive/2026-10-19/MANIFEST.txt
- Phase 2 boot-stage：同目录 phase2/MANIFEST.jsonl
- Phase 7/8/9：对应 phase7/、phase8/、phase9/ 下 MANIFEST.json
- 本次收尾：同目录 phase9-closeout/ 下日志、报告、final-state.json、MANIFEST.json
- Phase 9 报告：phase9/final-reports/production/、debug/；当前收尾报告：phase9-closeout/reports/

各报告是离线逻辑、假对象、临时回环端口的结果，不证明硬件停止回路或实机时序。

## 本次收尾最终结果

12 包 /tmp 独立构建通过；production/debug 每个模式：
valve_detector 471 通过，HM 85 通过，driver 134 通过、1 项上游版权检查跳过。
各 691 项、0 失败、0 错误，隔离拒绝事件 0；语句与分支合计覆盖率 41.31%。
文档两份 YAML 示例均通过真实解析器验证，继承驱动百分比 100；未创建 ROS/SDK/电机对象。
所有备份保留，运行 main 与五项运动关联服务的 PID、启动时间、重启次数保持原样。
本次没有新增 tag，没有推送、部署、重启或合并 main。


后续 SDK 来源复核：现场 236 个源码/类型文件全部匹配官方 841a625，CI 依赖已对齐。
新的 /tmp 独立 12 包构建和双模式各 691 项再次通过，0 失败/错误、1 项原有跳过；现场配置与服务未变。
证据归档：/home/dog/agx_arm_archive/2026-10-19/limit-review/MANIFEST.json；详情见 limit-provenance-review.md。

## 用户确认：保留现有限位，待现场验收

用户答复：“暂时没有，保留现有限位并列为验收项”。
保留现场 URDF、SDK、Web 和 Servo 守护现值，不自动替换模型或调整限位。
Nero J6：URDF/Web 上限 0.95 rad，现场 SDK 上限 0.959932 rad；按候选守护默认 0.002 rad 余量推导，上限 0.948 rad。
厂家型号/固件限位依据与真机范围验收继续标为未完成；取得资料后再审查。
本次仅记录决定，未部署、未操作硬件或服务；合并 main 和 verified tag 仍需后续验收与明确批准。
