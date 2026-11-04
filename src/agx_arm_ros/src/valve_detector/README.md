# valve_detector

订阅 ROS 2 相机图像话题，输出阀门候选框、置信度和标注图像。

## 接口

- 输入：`sensor_msgs/msg/Image`，默认 `/camera/color/image_raw`
- 输出：默认 `/valve_detector/detections`；安装 `vision_msgs` 时类型为 `vision_msgs/msg/Detection2DArray`，未安装时为 JSON `std_msgs/msg/String`
- 输出：标注图像，默认 `/valve_detector/image_annotated`
- 输出：JSON 文本，默认 `/valve_detector/detections_json`

当前默认实现是无模型权重的 OpenCV 基线，结合圆形检测和轮廓几何判断“阀门样目标”。它适合先验证相机话题、图像编码和坐标框链路；要达到现场可靠识别，应将 `detector.py` 替换为训练好的阀门模型推理实现，ROS 话题接口无需改变。

## 编译和启动

```bash
cd ~/agx_arm_ros_stage
colcon build --packages-select valve_detector
source install/setup.bash
ros2 launch valve_detector valve_detector.launch.py \
  image_topic:=/camera/color/image_raw
```

查看识别结果：

```bash
ros2 topic echo /valve_detector/detections
ros2 topic echo /valve_detector/detections_json
```

如果 Orbbec 驱动实际发布的是其他图像话题，先执行 `ros2 topic list | grep image`，再通过 `image_topic:=...` 覆盖。

## 按需获取稳定 XYZ

检测节点持续发布逐帧结果；需要用于定位的 XYZ 时，调用只读服务：

```bash
ros2 service call /valve_detector/get_xyz_3s std_srvs/srv/Trigger '{}'
```

服务只取最近 3 秒有效且同一相机坐标系的样本，按 OpenCV 圆周边缘支持度评分排序，对分数最高的 20% 求 XYZ 算术平均。返回值还包括入选帧数、XYZ 标准差和最新数据年龄。少于 10 帧、最近 0.5 秒无有效样本、彩色图与深度图时间戳差超过 0.12 秒，或目标在 3 秒内移动超过 25 像素时，不返回坐标；停止移动并保持约 3 秒后再查询。这里的评分不是神经网络的语义置信度，XYZ 是相机光学坐标系，未经相机到夹爪的外参转换。
# Jetson 网页中的底盘导航

## 点位阀门作业（手轮）

Web 的“点位阀门作业”通过真实 HRSNAV、`/valve_detector/get_xyz_3s` 和机械臂 ROS 规划／执行接口工作。
打开页面不会自动操作设备。先在底盘导航选择地图和点位，确认停稳，再点击“核对到达并读取阀门 XYZ”。
系统检查地图和点位距离，停止前往点位，并读取稳定视觉坐标及机械臂健康反馈。

通过机械臂微调或拖动示教分段记录接近和退出 TCP 位置，并记录夹爪实际开口。
退出拖动示教并等待控制器对齐后才能记录和执行；每段运动沿用 50 mm／15°、关节规划偏转 20° 的边界。
夹爪提供每次 1 mm 的实际开合请求，沿用低力度及实际开口核验。动作按所选步骤预览和执行，未自动串联所有动作。

手轮转动需手动示教基座坐标中的手轮中心、配置实际轴向及开阀方向。相机光学坐标不可直接作为基座坐标；
本版本不会用未经手眼标定的 XYZ 自动生成接近或夹持位置。转动计算同时改变 TCP 位置和姿态，沿手轮圆弧运动。

“持续分段开阀”不限累计角度，但要求现场确认的力矩增量阈值及真实、非全零的关节力矩反馈。
保存参数时记录力矩基准；重新启动不会自动提高或重置基准。每段角度限于 0.2–5°，由真实 MoveIt 规划后执行。
基准和阈值需在正常夹持姿态下标定，关节载荷增量检查不等同于末端力控。

监控运行于 ROS 执行循环，不等待慢 HTTP 请求：页面心跳超过 2 秒、反馈失效、负载超限或末端持续无进展时请求停止。
作业期间拒绝其他页面及底盘的新运动请求；作业位置／朝向变化也中止动作。
受阻、关节限位、规划失败都不会标记“阀门已开”，不会自动松爪或重新抓握。
达到关节范围后需要操作者停止、退出和重新抓握；继续作业前重新准备和检查。

配置和示教数据保存在 Jetson `/home/dog/.config/agx-studio/valve-workflows.json`，按地图及点位 ID 分开保存。
服务重启后不恢复正在执行的动作，需要重新准备作业。现场实际开阀及受阻阈值仍需通过实物标定和验证。

在 `http://192.168.10.45:8082/#chassis` 打开底盘导航区域，输入底盘导航系统的账号和密码后连接。
Jetson 使用 `/home/dog/agx_arm_ws/src/hrsnav/fishnav_sdk/fishnav_sdk` 的 HTTP 客户端访问
`192.168.123.100:8888`；地图、定位和运动由底盘执行，页面无需浏览器直接访问底盘网段。
密码和 Token 只保留在 Web 进程内存中，Web 服务重启后需重新登录。

选择地图后显示地图和点位。底盘 2D 地图接口不可用时，读取 3D PCD 并生成 XY 俯视图；
支持 binary/ascii PCD，单个点云下载上限 96 MiB。俯视图根据真实点云坐标绘制点位及可用的位置反馈。
仅有 PNG 且无坐标变换信息时不绘制位置标记。

使用顺序：站立 → 选择地图并启动导航 → 核对实际位置和朝向 → 勾选定位确认 → 选择点位并前往。
前往点位使用底盘已配置的速度和避障参数。导航运行中不能执行姿态任务，先停止前往点位并关闭导航后再坐下。
暂停、继续、停止前往点位及关闭导航均通过底盘接口执行；打开页面或加载地图不会启动导航和运动。
状态不可用时禁止启动新的运动，停止请求可独立于地图加载发送。

站立和坐下复用底盘上仅含 `robot_stand` / `robot_crouch` 的单次任务；缺少时网页自动创建并核验单步任务，不会执行带导航后续步骤的姿态任务。
接口完成状态不代表物理动作到位，需核对底盘反馈和现场动作。

Jetson 的有线口需要能够直达 `192.168.123.100`。已在 NetworkManager 的有线连接中持久保存 `192.168.123.99/24`，保留 DHCP 地址和网关。
