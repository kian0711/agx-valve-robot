# 开机恢复入口

唯一维护入口为 `/home/dog/agx_arm/deploy/nero-startup`。systemd 覆盖配置位于 `deploy/consolidated/systemd/system/nero-initial-position.service.d/zz-agx-workspace.conf`，安装到同名 `/etc/systemd/system/nero-initial-position.service.d/` 后执行 daemon-reload。

私有配置使用工作区 `runtime-private/config/boot-home.json` 和 `initial_position.json`，禁止提交。导航 SDK 使用工作区 `install/nav-sdk/lib/python3.10/site-packages`。保留原启动脚本全部故障检查、速度和限位阈值。

执行恢复前须确保其他控制会话暂停，并释放 ROS 控制服务对 CAN 的使用。该开机阶段先检查底盘与急停，然后进行规划前限位对齐；完整回到记录位置仍依赖后续受保护的规划流程。不得绕过故障状态直接使能。

离线验证：`python3 deploy/nero-startup/test_startup.py`。

2026-12-01 实机验证：CAN 准备和底盘就绪检查通过，随后在使能前检测到 `JOINT_COMMUNICATION_ERR(0x5)` 并停止，未下发回位轨迹。四项离线保护测试通过。已恢复 web、servo、planning、driver 用户服务。故障日志保存在本机 `runtime-private/boot-recovery-20261201-231120/startup-journal.log`，这不表示实际回位成功。需要排查机械臂通信异常后重新验证。


## 退限与自动回位的交接

系统服务每次开机只执行一次。先检查底盘、七轴反馈和已核验的现场姿态。
符合原有开机范围时，仅对超限轴以 5% 速度向内调整。停稳后连续核验四组关节反馈、
七个驱动、控制模式和目标误差。记录本次 boot_id 和实测角度，状态为 waiting。
驱动上线后，BootHome 对比七轴角度，偏差超过 0.15° 或核验失败时阻止自动续动。
收纳与腕部展开均按 4°/s 规划，最终以真实反馈和 ready 状态为准。

仅重启 Jetson 且七轴已使能时，SDK 只核验已保存的初始位。如果已到位，
BootHome 核验控制就绪和停稳，不重复收腕展开。已使能但姿态不同、超出自动范围、
驱动故障、急停或反馈异常时，不强制回位。不要在同一次开机内重启退限服务重放动作。
私有状态在 runtime-private/config/boot-home-state.json。

## 自动启动顺序

1. 已启用的系统单元 `nero-initial-position.service` 准备 CAN、检查底盘/急停，执行 5% 速度的受限内收。若状态仅为 0x5，且七个驱动均失能、反馈完整、无驱动故障、角度稳定，允许调用一次官方清错；清错后重新核验状态和稳定角度，失败立即停止。不会清除其他故障、循环重试或放宽运动限制。
2. `agx-arm-driver` 等待上述系统单元退出后启动。现有 `BootHome` 按本次 boot_id 自动执行完整 MoveIt 回位并核验真实角度，未通过时不解锁。
3. `agx-gripper-ready.service` 独立检查 CAN 上的夹爪反馈和 100 mm 配置。只查询参数，不使能、不校零、不开合。夹爪自检通过不代表整臂允许运动。网页和 G11 保留原有的运动保护。
4. `agx-camera.service` 只等已验证的 USB 拓扑和共享 CAN 总线收包，不等待网页、规划、夹爪或回位。运行中如果 USB 拓扑变化或已在线的 CAN 停止收包，保留故障锁。
5. 开机对齐分别记录相对收纳位置和已核验初始位置的角度偏差。收纳位判断失败时，仅对七轴合成偏差不超过 10° 的已核验初始位附近姿态重新检查向内微调。检查须匹配已保存姿态，并沿用原有 SDK 和模型限制。禁止用当前超限读数生成参考位。大幅折腕仍需受控恢复。
6. `agx-boot-evidence.timer` 每 15 秒采集新鲜的七轴角度、状态和开机阶段。对比前一启动周期最后的有效样本与本次 COLD_BOOT_FEEDBACK。采样间隙不能证明何时发生移动，历史记录不参与控制。

运行时准备脚本及初始位置统一经 `agx_studio_common.paths.autostart_path()` 指向本工作区，不再依赖 `/home/dog/nero_autostart`。夹爪命令见 `tools/GRIPPER_CONTROL.md`。

重启验收（本次部署不主动重启）：

```bash
systemctl status nero-initial-position.service --no-pager
systemctl --user status agx-gripper-ready.service --no-pager
cat /home/dog/agx_arm/runtime-private/config/boot-home-state.json
cat /home/dog/agx_arm/runtime-private/config/gripper-boot-state.json
cd /home/dog/agx_arm
python3 tools/gripper_control.py
```

两份状态文件必须属于当前 `/proc/sys/kernel/random/boot_id`，并为 ready；完整冷启动结果必须在实际重启后验收，不能用离线测试或当前会话检查替代。夹爪校零是否跨整机断电保持，也应通过重启后的实物小幅开合确认；程序不会以未知爪口位置自动校零。
