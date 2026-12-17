# 机器狗公网接入和故障定位

操作页 [机器人监测](https://market.safeprohrs.com/robot-video/)，接口见 [浏览器 SDK](browser-sdk/ROBOT_API.md)。
所有安装、配置、构建、服务调整和提交经 PROJECT_ENTRY.md 总入口写锁。以在用版本为准，保留其他设备、原有 supervisor 进程和本机安全控制器。

## 部署清单

| 路径 | dog-001 的服务器回环端口 | 运行端 |
|---|---:|---|
| 视频、设备能力、原 MJPEG | 19011 | 底盘 video + tunnel |
| 控制 | 19013 | Jetson 现有控制服务和专用隧道 |
| maps、tasks 及子路径 | 19014 | 底盘 navigation + navigation-tunnel |
| pointcloud、ws/telemetry | 19016 | 底盘 spatial + spatial-tunnel |
| health | 19017 | 云端 agx-fleet-health.service |

19015 已由底盘故障记录服务使用。端口为本设备现状，不可照搬到下一台。每台设备独立隧道身份、密钥、导航凭据、动作数据库和端口。SSH 只向服务器回环地址转发，服务端须禁止 GatewayPorts。新增设备不得默认启用手动控制。

1. 从在用私有注册表读取所有条目。新设备先核实 ID、name、remote_port 和两个端点的空闲端口。合并模式只需这三个字段。分进程模式另登记 navigation_port、spatial_port，并在设备私有配置设置相同端口与 gateway_role=video。三个端口分别供独立 SSH 进程使用。只给已装好诊断接口的设备登记 read_sha256，值为专属只读密钥原始 UTF-8 字节的 SHA-256 小写十六进制摘要。只在私有脚本内计算，不打印密钥或摘要。
2. 核对设备身份、无任务运行、无控制操作。备份安装文件和私有配置。在底盘现有上传目录同步 tools 下的 cloud_gimbal_video.py、cloud_video_tunnel.py、robot_gateway.py、robot_data_service.py 和 live_cloud.py，以及 chassis 下的 tunnel-loop.sh 和 split-services.conf。保持入口 PID 1、原网络、私有文件和 robot-health。合并 supervisor 的 include 项指向本台安装目录的 split-services.conf。模板默认 /root/agx-video-upload，其他安装路径要统一替换模板中的绝对路径。
3. supervisorctl reread 先确认只新增预期进程。启动 spatial 及两条新隧道，停旧合并 video 后再启动 navigation，最后启动独立 video 和更新原 tunnel。任一时刻只有 navigation 或原合并服务能写任务。核对所有隧道端口只监听服务器回环地址。未启用分进程的设备继续使用旧配置，不包含新增进程。
4. 在总入口私有输出目录执行下列构建。部署前对照云端现有站点配置和设备列表检查差异。不要覆盖其他业务路由。

```sh
python3 tools/render_cloud_video_fleet.py --registry runtime-private/cloud-video/fleet-registry.json --health-port 19017 --output runtime-private/cloud-video/fleet-generated
javac --release 8 -d runtime-private/cloud-video/fleet-generated tools/FleetHealth.java
```

5. 服务器使用 Java 8。服务账号 agx-fleet-health 无登录 shell，/opt/agx-fleet-health 由 root 持有、服务组只读。将 FleetHealth.class 和 health.registry 放在该目录，后者 root:agx-fleet-health 0640。/etc/agx-fleet-health.env 中 HEALTH_PORT 与构建参数一致。安装 fleet-health.service 为 agx-fleet-health.service 并启用，更新注册表后重启此服务。仅把 index.html、robot-client.mjs、devices.json 放在 /usr/share/nginx/html/agx-robot-video/。不要发布整个生成目录。先安装 SDK，再更新 /etc/nginx/snippets/agx-robot-video.conf，经 nginx -t 验证后重载，最后切换设备列表和页面。
6. 使用有实际权限的私有接入文件运行 tools/probe_robot_gateway.py --access 接入文件路径。仅发起只读请求、预检和 WebSocket 鉴权。再检查 /health、/control/status、列表中其他设备和网页。空间数据验收加 --require-live-spatial。无点云发布者时检查原厂感知服务和场地条件，不自动启动导航或运动。

## 定位与回退

- 公网 502 时对照底盘 private 下 tunnel、spatial-tunnel、navigation-tunnel 的日志和云端监听。匿名探测的本机与公网均为 401 表示鉴权入口连通。连续三次本地 401 但公网 502/504 时，仅重连对应 SSH，原循环等待 15 秒再试。DNS、认证、设备服务异常需单独排查。
- 云端 journalctl -u agx-fleet-health 记录查询时发现的状态变化。健康页每 15 秒刷新。没有查询时不主动唤醒视频、导航或传感器。Wi-Fi 依赖现场已保存的网络，切换场地后核对到云服务器的单主机路由、网关和 DNS。
- 如需回退，先核实任务状态。先恢复原 Nginx 片段和页面，nginx -t 通过后重载。停新增进程及 video，恢复已核实的原合并配置和程序，再恢复原 video、tunnel，保留动作数据库。不要恢复旧数据库或重发未确认的命令。全程不重启底盘驱动。
