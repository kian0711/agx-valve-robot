# HM 电机调试功能包

依据用户提供《HM系列关节伺服电机使用手册 V1.06》，默认 SocketCAN `can2`、电机 ID 1、反馈主机 ID 0。独立于机械臂 `can0`，不修改导航或机械臂控制代码。

## 功能

- 监听连接、实时状态查询、寄存器读取、原始 TX/RX 日志。
- 手动使能、停止/待机（释放力矩）、故障清除、输出轴置零。
- MIT 位置斜坡、速度、扭矩三种调试模式；Kp/Kd、目标值和时长可配置。
- 页面失联、反馈过期、故障或温度达到 80°C 时请求待机。
- ROS `/hm_motor/status`（JSON String）、`/hm_motor/stop`（Trigger）。
- Web `/hm-motor`；API `/api/hm-motor/status`、`/link`、`POST /command`。

## 工作空间与启动

远端：`/home/dog/agx_arm_ws/src/agx_arm_ros/src/hm_motor_control`。

```bash
cd /home/dog/agx_arm_ws
source /opt/ros/humble/setup.bash
colcon build --packages-select hm_motor_control
source install/setup.bash
export AMENT_PREFIX_PATH="/home/dog/agx_arm_ws/install/hm_motor_control:${AMENT_PREFIX_PATH:-}"
export PYTHONPATH="/home/dog/agx_arm_ws/install/hm_motor_control/lib/python3.10/site-packages:${PYTHONPATH:-}"
ros2 run hm_motor_control hm_motor_node
```

电机服务仅监听 Jetson 本机 `127.0.0.1:8094`，外部通过现有 8082 Web 转发访问。用户服务 `hm-motor.service` 启动时不连接 CAN、不使能、不执行目标动作。

`hm-can1.service` 只准备已核对 VID/PID 的 PCAN-USB Pro FD `can2` 为经典 CAN 1 Mbps；已经启用的接口不关闭、不改速。若当前启用但速率不匹配，明确失败并保留原配置。绝不配置 `can0`。

部署时发现 USB 接口编号漂移，原机械臂 candleLight 被枚举为 can1。新增 `hm-can-routing.service`，在机械臂 SDK 开机服务之前按 USB VID/PID 和 PCAN dev_id 固定分工：candleLight=can0、PCAN 通道 A=can1、PCAN 通道 B=can2。运行时名称纠正必须先核对任务空闲并停止控制服务；不能在运动中手动执行 `can_routing.py`。电机连接还会重新核对 can2 的硬件身份，拒绝误连机械臂适配器。

本次恢复 CAN 时保留机械臂待核验门禁，暂停当前 boot_id 的自动回位，避免重新连接时突然运动。通过原网页手动恢复机械臂并实际核验成功后，可解除门禁；暂停不继承到下次开机。

## 调试顺序

1. 在网页连接 can2；连接本身仅监听。
2. 点击“读取电机参数”，确认 can_id=1、can_master=0 和 p_max/v_max/t_max 为正。
3. 点击“查询状态”，核对位置、速度、温度和故障码；不能收到反馈时不得直接使能。
4. 确认转动空间、负载和急停，显式点击使能。使能可能改变负载支撑状态；页面只能标记请求已发送，需核对现场。
5. 建议先填入当前位置、选择低斜坡速度和小目标变化。执行本次调试，并保持页面在前台。
6. 到时或停止会发 `FF FF FF FF FF FF FF FD`，切换待机/释放力矩；这是软件请求，不等同于实体急停或已验证停止。

## 协议依据与已知歧义

- 手册第 3–4 页：标准帧、8 字节、1 Mbps；MIT 控制发送到电机 ID，反馈发送到主机 ID。
- 第 4–5 页：位置 16 位，速度/Kp/Kd/扭矩各 12 位，大端位域；转换按 C 示例截断，不静默裁剪非法输入。
- 第 6–8 页：反馈首字节低 4 位为电机 ID，高 4 位为故障码；后续位置/速度/扭矩布局按示例解包。
- 第 8 页：FB 清除错误、FC 运行、FD 待机、FE 置零。
- 第 9–11 页：参数 ID 0x7FF、操作 0x33，寄存器内容小端 32 位；读取状态操作 0xCC。
- G36 表中扭矩上下限同为 -28 是笔误；运行量程必须取电机实际寄存器，不能据此猜成 ±28。
- 文中宣称 ID 0..127，状态却只回传低 4 位，因此本版只允许电机 ID 1..15，以免误识别。
- 温度表与文字中的电压裕量描述不一致；代码示例明确给出 MOS/转子温度，按此显示，电压从 v_bus 寄存器读取。
- 输出轴多圈寄存器表序号重复，按 HEX 0x50/0x51 区分。

本版未开放任意寄存器写入、ID/波特率修改或永久配置存储；置零需待机且明确确认。设备内置 can_timeout 会显示但不擅自修改，手册未明确其单位。通信中断时软件无法保证命令到达，应保留现场实体急停。

## 验证

```bash
cd src/agx_arm_ros/src/hm_motor_control
python3 -m unittest discover -s test -v
```

18 项测试覆盖报文端点/零值、字节序、量程、身份识别、连接不发包、明确使能、失联/反馈停止、斜坡与到时停止。测试使用假 CAN；开发部署不自动执行电机运动。实际联机状态和部署结论另记在工作区执行文档。


2026-10-14 换口验证：默认使用 PCAN 通道 B（Linux can2，dev_id=1）。保留 hm-can1.service 服务名兼容已有依赖，其实际准备程序为 can2_prepare.py。首次收到 ID 0 的有效响应 0100330801000000 和 01727f7ff7ff1d1d（电机 ID 1、故障 0、温度 29°C）；随后查询无回复，驱动重新绑定仍未恢复。当前尚未完成稳定通信及运动验证。已修正旧 Socket 关闭异常影响新会话的问题，20 项本地测试通过。


## 旋转与阀门任务（2026-10-14）

网页 `/hm-motor`：连接并读取参数 → 确认现场安全 → 使能 → 设置任务 → 执行。
支持按时间、按输出轴实际圈数、按反馈扭矩绝对值停止。所有任务必填停止扭矩；阀门模式同时设最大圈数和最长运行时间（至多 600 秒）。方向和速度以协议正负方向、rpm 表示，不自动认定正转为阀门打开方向。

`POST /api/hm-motor/command` 的 `cmd=run_operation`：`finish_mode=time|turns|valve`、`direction=positive|negative`、`rpm`、`duration_s`、`turns`、`torque_stop_nm`、`kd`，同原接口传 `client`、`site_safe`。必须已经由同一控制会话使能，且反馈为已使能。
状态接口的 `operation` 返回实际圈数、实测转速、峰值扭矩、用时和停止原因。按反馈解环计圈，不以设定转速乘时间推算。启停、扭矩阈值、计圈、最长时间、持续不动、反向、跳变、失联及故障停止均在后端执行。保留页面心跳，隐藏/关闭页面停止，重启不恢复运行。

扭矩为电机反馈估算值，阈值停止不是硬件力矩钳位，也不能证明阀门已打开；采样、制动和惯性可能造成超调。停止执行 FD，释放力矩，不保持位置。实际转速存在负载偏差，页面区分设定与实测。

状态语义由用户转述厂家于 2026-10-14 确认：高四位 0=待机、1=使能，其他值按异常处理。本次新增功能只做自动化模拟和线上只读验证，不自动运行阀门。
