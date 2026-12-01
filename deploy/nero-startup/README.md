# 开机恢复入口

唯一维护入口为 `/home/dog/agx_arm/deploy/nero-startup`。systemd 覆盖配置位于 `deploy/consolidated/systemd/system/nero-initial-position.service.d/zz-agx-workspace.conf`，安装到同名 `/etc/systemd/system/nero-initial-position.service.d/` 后执行 daemon-reload。

私有配置使用工作区 `runtime-private/config/boot-home.json` 和 `initial_position.json`，禁止提交。导航 SDK 使用工作区 `install/nav-sdk/lib/python3.10/site-packages`。保留原启动脚本全部故障检查、速度和限位阈值。

执行恢复前须确保其他控制会话暂停，并释放 ROS 控制服务对 CAN 的使用。该开机阶段先检查底盘与急停，然后进行规划前限位对齐；完整回到记录位置仍依赖后续受保护的规划流程。不得绕过故障状态直接使能。

离线验证：`python3 deploy/nero-startup/test_startup.py`。

2026-12-01 实机验证：CAN 准备和底盘就绪检查通过，随后在使能前检测到 `JOINT_COMMUNICATION_ERR(0x5)` 并停止，未下发回位轨迹。四项离线保护测试通过。已恢复 web、servo、planning、driver 用户服务。故障日志保存在本机 `runtime-private/boot-recovery-20261201-231120/startup-journal.log`，这不表示实际回位成功。需要排查机械臂通信异常后重新验证。
