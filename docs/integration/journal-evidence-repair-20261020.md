# 验收工具 journal 证据修复（2026-10-20）

## 范围与根因

只修改 tools、离线测试和文档。控制代码、限位、限速、碰撞、停稳阈值及停止策略不变；没有切换或重启服务，没有向 CAN/电机下发命令。

/proc/sys/kernel/random/boot_id 返回带连字符 UUID；journal 的 _BOOT_ID 使用32位十六进制。原 observer 直接比较/查询前者，得到空日志。原非最终 review 在 checkpoint.event_total=0 时仍可放行空 journal。这是验收采集漏洞，不能据此判断 S1 已通过或停止失效。

## 工具修复

- journal_evidence.py：UUID 规范化；统一按当前 UID、boot、unit 读取；空结果立即失败；JSON、来源、时间戳、混合 boot 均校验。
- field_snapshot_watch.py：与历史回放共用校验路径；每次采集必须非空；缺检查点、陈旧检查点或跨 boot 立即失败。armed 模式才允许回滚；离线 replay 明确禁止 armed。回滚前先保存失败记录。
- field_snapshot_review.py：即使 final=False，空 journal 也失败；独立 CLI 同样验证 journal 格式。
- collect_stop_chain.py：采集为空、STOP_CHAIN 为空或格式坏立即失败；不再静默忽略损坏记录；失败输出结构化报告，只有 plan+armed 才能回滚。
- field_startup_gate.py：只读观察现有服务至少60秒；固定 PID、重启计数、运行路径；每个服务必须有非空 journal；规划 NameError/traceback 阻断。
- field_environment.py：boot、NTP、wall/monotonic 连续性、journal 权限与七个服务来源、远端8082/8083、HTTP页面。Windows客户端另外验证两个 SSH 隧道端口；远端端口正常不等于隧道正常。
- field_accept_control.py：保存切换/回滚脚本模板，实际启动门调用同一只读核验实现，避免准备包和测试使用两套检查代码。默认仍 dry-run；真实切换仍要求现场就绪。

## live 空跑逐项结果

真实输入范围：2026-10-20 22:52:45–22:54:00（北京时间），live ddc78c7+9 WIP。

| 项目 | 结果 | 证据 |
|---|---|---|
| 原始 journal 采集 | 通过 | 31条，driver 5条、planning 26条；非空，boot/UID/时间戳合法 |
| 22:53 回位轨迹成功 | 日志存在 | planning 的 Execution completed: SUCCEEDED；不是完整停稳链证明 |
| field_snapshot_watch 离线回放 | 阻断，exit 2 | 历史数据没有 snapshot checkpoint；未伪造 stream_id/时间戳 |
| field_snapshot_review 离线回放 | 阻断，exit 2 | 没有有效 checkpoint、实际执行窗口起止事件 |
| collect_stop_chain 离线回放 | 阻断，exit 2 | STOP_CHAIN=0，立即拒绝 |
| 当前 live 启动门只读观察 | 通过 | 连续61.96秒；7服务 active、NRestarts=0，固定PID；361条非空 journal |
| 环境 | 通过 | 当前boot匹配、NTP同步、journal权限正常、8082/8083可达 |
| Windows隧道 | 通过 | localhost:8082/dog-ops HTTP200、77813字节；8083 TCP连接成功 |

旧 live 未包含新诊断代码，22:53真实日志不可能产生新版 checkpoint 和 STOP_CHAIN。没有从 SUCCEEDED 伪造 feedback_standstill，没有用合成数据冒充现场结果。因此“真实停止链证据全部非空并通过”尚未满足。工具测试中的合成完整链只用于验证正确数据能够通过，以及空数据会立即阻断。

## 准备状态

提交后重新准备独立验收目录，effector_type=none，production模式，暂停自动回位；原备份归档保留，live源码/9 WIP不动。新准备包保留 BLOCKED.json，原因是历史真实证据缺失，不能把历史回位作为严格停止链验收通过，也不能自动切换。当前实际运行仍为live ddc78c7+9 WIP。

后续需要用户明确决定如何满足缺失的真实证据前提；不得通过放宽核验或补造字段来解锁。再次现场就绪前，必须说明哪些是工具回归通过、哪些仍需候选人工动作才能获得。

S组全通过后的当前授权策略：候选保持运行、停住报告，等待用户决定是否继续N/H/J；任一失败立即回滚。此策略覆盖旧文档中“无论结果回滚”的历史描述。

## 回归结果

production：588通过、0失败；debug：588通过、0失败。新增25个验收工具用例（原563个用例保持通过）；包含UUID两种格式、空采集即时回滚、空review非最终模式也失败、坏JSON/UID/时间戳、缺检查点、空停止链、完整合成链正向验证、60秒下限和启动门首次空采集即阻断。xacro有1条原有Python弃用警告。测试使用原有离线硬件隔离插件、PYTHONDONTWRITEBYTECODE=1、-p no:cacheprovider。初次测试命令漏掉拆包路径/AMENT安装索引，收集失败；补齐隔离测试环境后上述两轮均完整通过。
