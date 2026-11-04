# 系统 journal 采集与 P0 回滚修复（2026-10-20）

## 范围

仅验收工具、测试、文档；没有修改控制代码、限位/限速/碰撞/停稳阈值或停止策略。没有切换、启动、重启服务，没有发送 CAN/电机命令，也没有修改 journald 配置。当前 live ddc78c7+9 WIP 保持原样。

## 查证与修复

本机 /var/log/journal 不存在，/run/log/journal 存在；dog 属于 adm。统一读取系统 journal，通过 _SYSTEMD_USER_UNIT=<unit>、_BOOT_ID=<32hex> 与 -b 精确选择；不使用 journalctl --user。systemctl --user 仍是正确的 user 服务管理方式，与 journalctl --user 是不同接口。

上一版 b1149c5 的 journal_evidence 实际已经没有 --user，但依赖 _UID 查询和启动瞬间的 --since 窄窗口。本次按服务查询当前 boot 的完整日志，启动门扫描规划异常时只看本次启动区间，结束前要求当前进程生命周期内也有实际日志。不会把历史日志当成本次进程启动成功证据。每次原始采集为空仍立即报错，包含具体命令、stderr 与落盘路径。

所有采集者共用 journal_evidence；按单个服务查询。已完成且卸载的 oneshot 用当前 boot 的字段枚举发现后再逐个服务查询。此枚举只是发现名称，不代替服务日志。每次 stdout/stderr/命令/退出码先保存在准备目录，再做 JSON 与 snapshot/STOP_CHAIN 核验；stdout/stderr flush+fsync，不依赖内存 journal 后续仍存在。

## P0

rollback 不再调用 journal、健康状态、PID/NRestarts、Git、manifest 或快照核验。恢复 approved unit/config 备份、daemon-reload、启动原 live；恢复结果明确是“已请求启动”，健康状态由独立只读检查报告。任何只读证据失败都不能再次停掉恢复的 live。

不再读取 systemd-state-before.json 来决定恢复哪些 unit，直接从 approved unit 备份恢复。BLOCKED 也不阻止已授权 rollback。观察器 PID/session 清理仅尽力执行，文件损坏或清理进程失败不会阻断恢复脚本。

离线 P0 测试：诊断/manifest/BLOCKED/PREPARED 文件故意损坏；所有 read/digest/snapshot/Git/健康核验替身都抛异常，直接 rollback 与命令行 rollback 两条路径仍执行 stop→restore→daemon-reload→start。另用假的 python 执行器注入清理退出码23，真实 Bash wrapper 仍继续分派恢复（exit0）；全程没有真正执行服务或运动命令。

## live 只读空跑

连续观察60.95秒，7服务 active、固定PID、NRestarts=0，共2065条 JSON 记录。所有查询 stderr 为空，均按当前 boot 精确查询。没有运行任何 start/stop/restart。

| 服务 | JSON记录数 |
|---|---:|
| agx-arm-driver.service | 191 |
| agx-arm-planning.service | 1053 |
| agx-arm-servo.service | 144 |
| agx-camera.service | 371 |
| agx-valve-detector.service | 140 |
| agx-web.service | 72 |
| hm-motor.service | 94 |

实际命令：

```bash
journalctl _SYSTEMD_USER_UNIT=agx-arm-driver.service _BOOT_ID=2cc66cc4e476449ea910ec62fea22018 -b --no-pager -o json
journalctl _SYSTEMD_USER_UNIT=agx-arm-planning.service _BOOT_ID=2cc66cc4e476449ea910ec62fea22018 -b --no-pager -o json
journalctl _SYSTEMD_USER_UNIT=agx-arm-servo.service _BOOT_ID=2cc66cc4e476449ea910ec62fea22018 -b --no-pager -o json
journalctl _SYSTEMD_USER_UNIT=agx-camera.service _BOOT_ID=2cc66cc4e476449ea910ec62fea22018 -b --no-pager -o json
journalctl _SYSTEMD_USER_UNIT=agx-valve-detector.service _BOOT_ID=2cc66cc4e476449ea910ec62fea22018 -b --no-pager -o json
journalctl _SYSTEMD_USER_UNIT=agx-web.service _BOOT_ID=2cc66cc4e476449ea910ec62fea22018 -b --no-pager -o json
journalctl _SYSTEMD_USER_UNIT=hm-motor.service _BOOT_ID=2cc66cc4e476449ea910ec62fea22018 -b --no-pager -o json
```

原始文件、命令与stderr路径见准备包 live-empty-run/service-journal-results.json 和 journal-captures/startup/。当前boot全量记录包含此前运行历史；当前进程的60秒稳定性和本次进程生命周期日志另行核对，不混同为运动验收通过。

## 回归

production、debug 各594通过、0失败（含31个工具测试）。无CAN/SDK/真实ROS节点，沿用离线隔离插件、PYTHONDONTWRITEBYTECODE=1、-p no:cacheprovider。停止链现场证据仍须候选现场运行时产生；历史live缺打点的豁免保持不变，不豁免候选现场严格核验。

## systemd249 字段枚举兼容性

实机验证 -F 不接受 _BOOT_ID=... 匹配参数；名称枚举使用 journalctl -b -F _SYSTEMD_USER_UNIT --no-pager。它只用于发现可能已卸载的 oneshot 名称，不作为任何验收证据。每个发现的名称仍以精确 _SYSTEMD_USER_UNIT + 32位_BOOT_ID + -b 查询并验证；其他boot/未运行任务的空来源不会替代必需的7服务证据。真实环境预检已覆盖此路径。
