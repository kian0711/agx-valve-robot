# 机器人整项目唯一研发入口

总入口：Jetson `dog@192.168.1.26:/home/dog/agx_arm`。
本机 `/home/kian/hrs/project.py` 只是连接此入口的启动器，不是另一套机器人运行版本。
所有 Codex 会话都先读本文件及 AGENTS.md；禁止根据旧聊天记忆选择日期副本。

跨模块研发先读 [总架构与会话分工](docs/PROJECT_ARCHITECTURE.md) 和 [v1 接口清单](docs/interfaces.v1.json)。v1 为设计约定，当前运行协议继续有效。

## 使用

本机查看清单：`python3 /home/kian/hrs/project.py status`。
本机修改 Jetson：`python3 /home/kian/hrs/project.py --reason "任务说明" run -- bash`。
在这个前台 shell 内完成本次编辑、验证、部署与 Git 提交，不要后台化写任务。
G11 交叉编译需要本机工具链：在 `/home/kian/hrs` 执行
`python3 project.py --target g11 --reason "任务说明" run -- bash`。
直接登录 Jetson 时：`python3 /home/dog/agx_arm/tools/project_entry.py --reason "任务说明" run -- bash`。
命令正常退出、异常退出后释放写锁；其他会话只读检查可并行，写入须等锁。
不允许删锁文件、绕过 hook、另建副本继续写。网络断开时本机启动器停止本机写进程。

## 模块清单（只有这里登记的位置可维护）

| 模块 | 唯一源码 / 构建位置 | 运行位置 / 说明 |
|---|---|---|
| 机械臂、夹爪、启动、网页 | `/home/dog/agx_arm/src`、`deploy`、`tools` | 本目录 install 为生成物，先改源码再部署 |
| G11 遥控器 | 本机 `/home/kian/hrs/g11-hm-control`、`g11-build` | Jetson `/home/dog/g11-hm-control`、`g11-camera-rtsp` 是安装端，不独立研发；修改从总入口的 g11 目标进入 |
| 消防定位 / 三维地图 | `/home/dog/map3d_20261103/server.py`、`viewer.html`、`fire_live_mqtt.py`、`embed.js` | 当前在用模块；统一受总入口锁管理。共享界面由 `tools/deploy_console_theme.py` 生成，禁止直接改其标记块 |
| 公网云台只读视频 | 本目录 tools/cloud_gimbal_video.py、cloud_video_tunnel.py、deploy/systemd/user/agx-cloud-video*.service、deploy/cloud-video | 底盘容器按需取流，Jetson 视频中转已停用；服务器 /var/lib/agx-video 仅安装专用 SSH 账号和读取示例，回环端口 19011，公网观看经现有 HTTPS nginx 的 /gimbal-live/；现场配置和密钥在 runtime-private/cloud-video |
| 底盘容器主动视频上传 / 浏览器 SDK | 本目录 deploy/cloud-video/chassis、browser-sdk、fleet.html，tools/render_cloud_video_fleet.py | 底盘 192.168.123.100:24 的 /root/agx-video-upload 为安装端；服务器 /robot-video/ 按设备 ID 展示；原观看入口转到设备页，禁止回退 Jetson 中转；底盘公网连接仍待修复 |
| 机械臂实时视频 | `/home/dog/arm-video-rtc` | `.venv` 是运行依赖，不上传 |
| 底盘安全 / 速度桥 / 语音 | `/home/dog/ros2_ws/src` | build、install 为构建产物；禁止在 install 直接研发 |
| 底盘故障记录 / 恢复检查 | 本目录 `tools/robot_fault_monitor.py`、`deploy/robot-health` | 底盘容器 supervisor 与 Jetson `agx-robot-health.service`；网页 `/robot-health/`，只读监测与恢复指引，不自动运动；日志及只读密钥仅在 private/runtime-private |
| 登录网关 | `/home/dog/agx_arm/deploy/web-login` | hrs-web-login.service |
| 网页反向代理 | `/etc/nginx/sites-available/agx-studio` | 现场配置；变更经总入口，提取无敏感信息的部署模板后再提交 |

AGX Git：`https://github.com/kian0711/agx-valve-robot.git`，沿用 `refactor/arm-control-decoupling-20261113`。
G11 Git：`https://github.com/kian0711/G11-.git`，沿用 `main`。保留两个仓库历史，研发流程只有上述总入口。
未登记模块先核实实际服务与源码并更新清单，不得临时创建另一套维护版。
历史目录、备份、临时合并审查目录仅恢复/审查，不是研发入口；不要删除未归档改动。
凭据、锁元数据、现场日志只在 runtime-private；禁止提交。现有外部模块仍按清单使用，不因入口治理自动搬迁或重启机械设备。

## 规则边界

全局 AGENTS.md、项目 AGENTS.md、入口检查和共享 flock 写锁共同约束正常 Codex 工作。
Git hook 要求有效写锁；它们不是操作系统强制访问隔离。root/同一账号手动绕过仍可能写文件。
已有会话应在下次修改前重新读取规则；其他电脑需安装同一全局入口规则并连接此 Jetson。
