# Nero 原装 100 mm 夹爪直接控制

在唯一工作区执行，保持机械臂服务运行和 CAN 控制，不切换厂家网页控制模式，不同时执行其他机械臂或夹爪任务。此工具用于本机已校准的 JXB2_DRV H-V1.3.0 / V2.0.7 夹爪、节点 A（ID10），主控软件 1.2.0（SDK v120）。更换设备或零点变化后须重新确认实物闭合位置并通过厂家接口校零。

```bash
cd /home/dog/agx_arm
python3 tools/gripper_control.py                 # 只读检查
python3 tools/gripper_control.py --width-mm 20   # 张开并保持 20 mm，默认 1 N
python3 tools/gripper_control.py --width-mm 0    # 闭合并保持
```

显式运动命令允许 0–100 mm，夹持力 0.1–3 N，默认 1 N；范围不代表已经验证满行程或负载能力。成功后保持目标，程序退出不会自动闭合。异常时尝试失能夹爪；不发送机械臂使能、回位或模式切换命令。检查反馈频率、故障位、关节位置稳定性及连续三次到位反馈。现场应保持爪口安全，勿与其他控制会话并发使用。日志只写入被 Git 忽略的 `runtime-private/logs/gripper-direct.jsonl`。

2026-12-01 排查结果：厂家原生接口确认 100 mm 配置和闭合位置校零成功。随后官方 SDK `move_gripper_m` 的 2、5、20 mm 开合反馈通过；保持 20 mm 时，用户确认实物约有 2 cm 间隙。校零前 SDK 配置/校零调用无 0x476 成功应答，不能据此断言硬件损坏。SDK 将夹爪状态 bit 7 命名为 homing_status，而本机厂家管理程序显示为 stall_protect；本工具对该位置位报错，不以该位未置位否认已完成的厂家校零。

厂家网页控制权切换期间本机曾失能下沉并报 0x5，之后已通过原受保护流程恢复回位。不要为了操作夹爪切换整臂控制权。此工具独立于现有网页桥接层；本次没有改写其他会话尚未提交的网页/桥接代码。

参考：[官方夹爪 API](https://github.com/agilexrobotics/pyAgxArm/blob/master/docs/effector/agx_gripper/agx_gripper_api.md)。厂商接口的配置、校零结果以及实机测试记录位于本机 `runtime-private/gripper-official-20261201/`。没有升级固件或修改节点 ID。

离线保护测试：`python3 tools/test_gripper_control.py`。
