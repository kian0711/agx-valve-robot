# Nero 末端长按点动界面（本机 Windows）

本目录只放在本机。界面用 Windows 自带的 Python/Tkinter 打开，通过已有的 SSH 密钥连接 Jetson。连接时会把 `remote_bridge.py` 的源码压缩后传给远端 Python 进程执行；**不在 Jetson 上部署源码或修改配置**。ROS 自身可能产生运行日志。

## 启动

在本机 PowerShell 中：

```powershell
cd 'D:\deskpo\小狗开阀门\nero_tcp_gui'
py -3.13 hold_app.py
```

也可以双击 [启动界面.cmd](启动界面.cmd)。

点击“连接”。默认地址是 `dog@192.168.10.45`，工作区为 `/home/dog/agx_arm_ws`。如果 Jetson IP 变化，可在界面上修改。SSH 使用已配置的密钥，不会要求在界面内输入或保存密码。

Jetson 侧需要已启动 Nero 真机驱动，以及 `agx_arm_moveit demo.launch.py`（当前使用 `arm_type:=nero effector_type:=agx_gripper follow:=true auto_control_gate:=true`）。界面不负责启动、使能机械臂，也不会在连接时移动它。

## 操作

1. 看“实时 TCP”和连接/故障状态。所有位置以 `base_link` 为坐标系，TCP 是 `tcp_link`，单位为 mm；姿态以 Roll/Pitch/Yaw 度数显示。
2. 设置平移/旋转速度，按住 `X/Y/Z/Roll/Pitch/Yaw` 的 `+`、`−` 按钮持续移动。旋转按钮绕底座坐标轴调整。按下时先规划一条最长 30 mm 或 10° 的连续轨迹，并按设定速度执行；松开即发送停止请求。
3. 鼠标移出按钮、窗口失焦、SSH 心跳超过 0.6 秒未送达、反馈超时或单次长按达到 30 mm / 10° / 25 秒，也会请求停止。重新按住可继续。
4. 红色“停止”按钮或 Esc 会请求取消轨迹、关闭控制门，并让机械臂保持当前关节位置。实体急停仍应保持可及。
5. 夹爪区域显示实时开口、夹持力和使能/回零状态。界面自动只读查询设备最大行程（本机设备为 100 mm）。点击“张开 +5 mm”或“闭合 −5 mm”只改变夹爪开口，力度固定 0.5 N；每次等实际反馈到位后才能再点。“张开到设备最大”会再次确认空载和空间，随后按 5 mm 一段逐步张开并核对反馈。

默认平移 5 mm/s、旋转 3°/s，MoveIt 先检查整段笛卡尔路径及模型碰撞，规划关节偏转不得超过 20°。控制器报成功后，桥还会核对真实 TCP 到位。松开会立即发送取消轨迹、关闭控制门和保持当前位置的请求；真实停止时间仍取决于 SSH、ROS 和机械臂响应，因此必须在现场保持实体急停可用。

原来的“先调整目标、再规划执行”界面仍保留在 `app.py`，可手动运行 `py -3.13 app.py`。

当前 Jetson 的 MoveIt 点云占据地图插件加载失败，规划无法检测现场全部障碍。执行前必须查看实物通道，尤其是在发生过碰撞之后。

夹爪按钮用已安装的 pyAgxArm 编码器生成独立 CAN `0x159` 指令，直接通过 SocketCAN 发送，并用 ROS `0x2A8` 反馈验证。这样不会打开机械臂共用控制门；但不应同时在 RViz 中执行机械臂或夹爪轨迹。

## 文件

- `hold_app.py`：默认长按点动窗口。
- `app.py`：SSH 连接与旧的精确目标界面。
- `remote_bridge.py`：临时远端 ROS 进程源码（从本机发送，不落盘）。
- `math3d.py`：姿态和距离计算。
- `test_math3d.py`：纯本地计算检查。
- `test_ui_logic.py`：反馈失效和规划按钮状态的纯本地检查。
- `test_hold_ui.py`：长按、松开、停止确认的纯本地检查。
- `smoke_plan.py`：只读连接并请求 5 mm 规划的联调检查；不执行轨迹。
- `smoke_hold.py`：只读检查 30 mm 连续平移与 10° 连续旋转轨迹及速度重定时；不执行轨迹。
- `smoke_gripper.py`：默认只读检查夹爪反馈和 SDK 编码帧；`--max-preview` 只读设备行程，只有显式指定 `--execute` 或 `--max-execute` 才会驱动实物。
