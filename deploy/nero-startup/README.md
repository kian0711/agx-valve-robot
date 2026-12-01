# 开机恢复入口

唯一维护入口为 `/home/dog/agx_arm/deploy/nero-startup`。systemd 覆盖配置位于 `deploy/consolidated/systemd/system/nero-initial-position.service.d/zz-agx-workspace.conf`，安装到同名 `/etc/systemd/system/nero-initial-position.service.d/` 后执行 daemon-reload。

私有配置使用工作区 `runtime-private/config/boot-home.json` 和 `initial_position.json`，禁止提交。导航 SDK 使用工作区 `install/nav-sdk/lib/python3.10/site-packages`。保留原启动脚本全部故障检查、速度和限位阈值。

执行恢复前须确保其他控制会话暂停，并释放 ROS 控制服务对 CAN 的使用。该开机阶段先检查底盘与急停，然后进行规划前限位对齐；完整回到记录位置仍依赖后续受保护的规划流程。不得绕过故障状态直接使能。

离线验证：`python3 deploy/nero-startup/test_startup.py`。

2026-12-01 实机验证：CAN 准备和底盘就绪检查通过，随后在使能前检测到 `JOINT_COMMUNICATION_ERR(0x5)` 并停止，未下发回位轨迹。四项离线保护测试通过。已恢复 web、servo、planning、driver 用户服务。故障日志保存在本机 `runtime-private/boot-recovery-20261201-231120/startup-journal.log`，这不表示实际回位成功。需要排查机械臂通信异常后重新验证。


## 自动启动顺序

1. 已启用的系统单元 `nero-initial-position.service` 准备 CAN、检查底盘/急停，执行 5% 速度的受限内收。若状态仅为 0x5，且七个驱动均失能、反馈完整、无驱动故障、角度稳定，允许调用一次官方清错；清错后重新核验状态和稳定角度，失败立即停止。不会清除其他故障、循环重试或放宽运动限制。
2. `agx-arm-driver` 等待上述系统单元退出后启动。现有 `BootHome` 按本次 boot_id 自动执行完整 MoveIt 回位并核验真实角度，未通过时不解锁。
3. 新的用户单元 `agx-gripper-ready.service` 等待完整回位和控制就绪，再检查夹爪新鲜反馈、故障位、关节稳定性及 100 mm 配置；只发送参数查询，不使能夹爪、不自动开合、不重新校零。失败不会停止已运行的机械臂服务。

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
