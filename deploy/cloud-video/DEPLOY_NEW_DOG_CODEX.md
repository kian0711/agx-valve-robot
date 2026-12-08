# 同型号机器狗部署指令（交给 Codex）

本文件用于把现有机器狗云端接入能力部署到另一台同型号机器狗。建议读取此文件所在的固定 Git 版本，并同时读取 [容器部署说明](chassis/README.md) 和 [HTTP / WebSocket 接入说明](browser-sdk/ROBOT_API.md)。

本版本包含服务器查看界面、视频转发、HTTP 点云与任务接口、WebSocket 电量和位姿接口的源码；不包含现场密码、API 密钥、SSH 私钥、地图数据或容器运行环境。安装前必须核实原厂 SDK 和运行依赖是否可用，不得把仅有 Git 源码当作完整可直接运行的系统镜像。

## 交给 Codex 的任务

请复用此版本的实现，在新机器狗上部署完整云端数据接入，并接入现有查看页面。先读取下面规则和关联文档，再执行；缺少设备地址或凭据时明确列出需要补充的信息，不猜测、不输出秘密值。

### 需要填写的信息

- 新设备 ID：dog-002（先核实未被使用）
- 显示名称：待填写
- 二开空间 SSH 地址：待填写
- SSH 端口：24（现场核实）
- SSH 用户：root（现场核实）
- SSH 登录凭据：通过安全方式另行提供
- 服务器地址：36.213.90.15
- 服务器 SSH 端口：65022（核实）
- 服务器维护凭据：通过安全方式另行提供
- 现有查看入口：https://market.safeprohrs.com/robot-video/
- 当前场地及对应地图 ID：现场确认，不默认沿用 dog-001 的地图

### 1. 研发与安装边界

1. 先读取仓库 PROJECT_ENTRY.md、AGENTS.md。现有整项目唯一研发入口为 Jetson dog@192.168.31.51:/home/dog/agx_arm；本机 project.py 只是入口启动器。
2. 任何修改、安装、服务重启、Git 提交/推送均须在该总入口写锁期间完成。锁被占用时等待，不删锁、不绕过 hook。
3. 无法访问总入口时先报告，不从历史副本部署，不另建研发 clone/worktree。Git 链接用于读取已发布代码与说明，不授权建立第二套研发入口。
4. 新狗二开空间是安装端。保留其原厂服务、网络与用户已有修改。不得整体覆盖其他机器人代码，不修改机械臂或底盘控制参数。
5. 不用真实运动验证数据接口。本任务只授权部署服务、注册设备和必要的服务器配置；现场运动验收另行授权。

### 2. 源码定位

- tools/cloud_gimbal_video.py：视频取流及服务入口。
- tools/cloud_video_tunnel.py：主动 SSH 隧道。
- tools/robot_gateway.py：鉴权、点云/任务 HTTP、视频/遥测 WebSocket。
- tools/render_cloud_video_fleet.py：生成每台设备的服务器路由和公开设备列表。
- tools/probe_robot_gateway.py：公网只读验收。
- deploy/cloud-video/chassis/：容器启动脚本及 supervisor 模板。
- deploy/cloud-video/fleet.html：服务器只读查看界面。
- deploy/cloud-video/browser-sdk/：接口说明和前端 SDK。
- src/hrsnav/fishnav_sdk/fishnav_sdk/nav_sdk/：仓库中的原厂 SDK 源码；安装 vendor/nav_sdk 时核实该版本与底盘接口兼容。

沿源码 import 与 sdk_path 核对所需原厂 nav_sdk；不得漏装依赖或把 vendor 安装目录当研发源。参考安装目录为 /root/agx-video-upload，先核实目标容器再使用。

### 3. 网络与隔离

1. 验证新狗自身网络能访问服务器 SSH 端口，区分网络不可达、连接拒绝和认证失败。不假定必须使用蒲公英，也不假定已启用蜂窝网络。
2. 运行链路为：底盘二开容器 → 主动 SSH 隧道 → 服务器 Nginx → HTTPS/WSS 浏览器。Jetson 不参与运行时中转。
3. 每台狗独立设备 ID、SSH 隧道账号/密钥、服务器回环端口、API 只读密钥、API 控制密钥及任务幂等数据库。
4. 检查服务器端口和已有设备注册表后分配未占用端口。dog-001 已使用的端口不可复用；禁止复制它的密钥给新狗。
5. 固定服务器主机公钥，限制隧道账号和端口，仅监听服务器回环地址，不把服务器 root 密码作为运行凭据。
6. 私有配置目录权限 0700、文件 0600；不得将凭据放入 Git、日志、URL、公开页面或公开设备列表。

### 4. 服务范围

复用现有配置字段，特别是 device_id、api_read_key、api_control_key、nav_credentials_file、action_store。原厂 API 登录与 SSH 登录是不同用途的凭据。

- HTTP 读取：实时点云、保存地图及点云、任务列表/详情、当前运行及运行详情。
- HTTP 控制：创建任务、设置任务程序、下发、暂停、恢复、取消。
- WebSocket：电量、充电状态、姿态位置、定位状态、TF/GNSS（有源时）和视频。
- 写接口使用独立控制密钥及 Idempotency-Key；保持持久化幂等与 outcome_unknown 语义，不自动重试运动指令。
- WebSocket 仅收数据，认证后不提供任意 ROS 发布或控制消息。
- 暂停/恢复使用任务运行 ID，不混用任务 ID 或导航暂停接口。

### 5. 点云和位姿

1. 核实新狗实际 ROS 话题、发布者、消息结构、机身坐标系和原厂接口，不能仅凭同型号认定完全相同。
2. 仅将真实且新鲜的数据标为 available；无数据返回明确不可用，不填零、不重放旧图。
3. 地图定位未完成时，可提供真实 odom 局部机身位姿，必须标明 frame_id=odom、map_localized=false。
4. 不把雷达或 IMU 安装点位姿冒充机身位姿。点云保留原始 frame_id，未完成坐标变换不得作为地图叠加点。
5. 不默认启动地图 20；先让现场人员确认正确场地地图。没有对应地图时报告需要建图。
6. 不降低定位匹配门槛制造定位成功。启动定位或重建地图资产前确认场地、接口含义及任务状态，不指定运动目标。

### 6. 服务器与查看页面

1. 在私有设备注册表中新增该狗，保留所有已有设备条目。
2. 通过 tools/render_cloud_video_fleet.py 生成路由和 devices.json，审查后安装。
3. 沿用现有 HTTPS server；先 nginx -t，再按项目规则重载。不得覆盖无关站点和其他机器狗的路由。
4. 界面入口 /robot-video/；按 ID 选择设备，输入只读密钥或导入只读接入文件。
5. 页面显示电量、视频、点云俯视/侧视、位置姿态、定位状态及任务列表/当前运行，保持只读。
6. API 前缀 /robot-api/dogs/{device_id}；独立身份必须贯穿 URL、响应 device_id 和鉴权。

### 7. 验证

先在总入口使用实际安装依赖执行适用测试：

- tools/test_robot_gateway.py
- tools/test_cloud_video_fleet.py
- tools/test_cloud_gimbal_video.py
- tools/test_robot_dashboard.cjs
- deploy/cloud-video/browser-sdk/robot-client.test.mjs

核实测试运行器与依赖；不能运行的项目明确报告原因，不宣称通过。

为新狗生成仅供验收的私有 access JSON，再调用 tools/probe_robot_gateway.py --access 私有文件路径。确认传感器和位姿源已启动后，加 --require-live-spatial 检查实时点云和位姿；地图绝对定位仍需单独检查 map_localized，不把局部位姿通过当作地图定位通过。

从公网实际验证：

- HTTP 点云和任务只读接口；
- 电量、位姿 WebSocket；
- 多张不同的新视频帧；
- 错误密钥被拒绝；
- dog-001 密钥不能读取或控制新狗，新狗密钥不能访问 dog-001；
- 原 dog-001 服务仍然正常；
- 页面切换设备、断开、离线和过期数据显示正确。

任务写接口只做模拟测试，不实际下发运动。检查进程退出恢复与容器启动配置；容器重启可能影响原厂服务，不能未经现场确认执行。未验证开机自启时明确标注。

### 8. 交付和版本管理

交付查看地址、每狗 HTTP/WSS 地址、前端说明/示例、仅含 device_id/base_url/read_token 的查看页接入文件。控制凭据独立保管，不混入只读分享包。

报告真实完成项、未完成项、网络出口、实际数据状态、坐标系、验证结果与限制。检查 Git 差异和敏感信息，只提交本任务修改；遵守配置的分支与推送规则，不强制推送、不覆盖远程历史。报告分支、Commit Hash 和实际推送结果。

## 当前版本的已知边界

dog-001 的实时点云与 odom 机身位姿已实测；现场确认不在地图 20 覆盖区域，因此不能据此宣称地图定位完成。容器重启自启、真实任务运动验收与完整浏览器视觉验收尚不能作为已完成项继承到新狗。另一台狗必须独立验收。

密钥和现场数据不随 Git 发布。读取私有仓库需要相应 GitHub 权限。
