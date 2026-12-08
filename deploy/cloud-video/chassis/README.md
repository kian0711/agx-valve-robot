# 底盘容器主动视频接入

唯一源码在 Jetson /home/dog/agx_arm；底盘 /root/agx-video-upload 仅为安装端。
视频运行链路：底盘已有 9011 WebRTC / 9014 只读抓图 → 容器编码 MJPEG → 容器主动建立 SSH 加密反向通道 → 公网 nginx。
Jetson 仅作为当前维护连接和源码入口，不参与新链路的取流、编码或运行时转发。
云端按需读取，最后一个读者退出后释放源连接，避免持续占用 4G 流量。

## 现场安装结构

- .venv：隔离依赖 aiortc 1.15.0、aiohttp 3.14.5、av 17.1.0、Pillow 9.0.1、numpy 1.21.5、supervisor 4.3.0。
- vendor/nav_sdk：从唯一源码入口同步的 SDK 安装副本，禁止在此研发。
- tools/cloud_gimbal_video.py、cloud_video_tunnel.py：唯一源码的安装副本。
- private/config.json、id_ed25519、known_hosts：现场配置和专用密钥，权限 0600，目录 0700。
- supervisor.conf：管理 video 和 tunnel；日志有大小限制。
- start.sh：启动现有容器内的上传服务；重复运行只查看状态。
- container-entrypoint.sh、supervisor-container.conf：可选容器启动入口，同时托管原 SSH 服务与视频服务。

实际容器没有 systemd，PID 1 是 sshd。本任务没有权限修改宿主机 Docker 配置，也没有改写 sshd。
当前已启动的 supervisord 管理运行服务；要实现容器重启自动恢复，必须在原容器管理配置中将启动命令设为：
```
/bin/sh /root/agx-video-upload/container-entrypoint.sh
```
这一步需要在现有容器管理端执行，不能把“程序正在运行”当作“容器重启自启已验证”。
仅重启上传子进程可在容器内使用：
```
/root/agx-video-upload/.venv/bin/supervisorctl -c /root/agx-video-upload/supervisor.conf restart video
```
所有维护仍须持有总入口写锁。不得重启底盘驱动或发送运动命令验证视频。

## 私有配置示例

```json
{
  "source_host": "127.0.0.1",
  "sdk_path": "/root/agx-video-upload/vendor",
  "listen_host": "0.0.0.0",
  "listen_port": 19011,
  "remote_port": 19011,
  "fps": 10,
  "width": 640,
  "quality": 70,
  "server_host": "SERVER_ADDRESS",
  "server_port": 65022,
  "server_user": "DEDICATED_DEVICE_ACCOUNT"
}
```

listen_host=0.0.0.0 仅用于用户要求的底盘局域网只读预览；默认旧部署仍是回环监听。
浏览器在能访问底盘的局域网/VPN 内打开 http://底盘IP:19011/。
容器网络为当前设备已有共享网络；该地址是否能从某台电脑访问取决于其路由，不依赖 Jetson 转发。
专用 SSH 账号不提供 shell；服务器保持 GatewayPorts=no，反向端口只监听 127.0.0.1。
固定服务器主机公钥；不使用服务器 root 密码作为运行凭据。
tunnel-loop.sh 每次连接退出后等待 15 秒再重试。网络未通时不得宣称已上传成功。

## 多台狗

每台狗使用独立设备 ID、独立密钥/账号、独立服务器回环端口。
无需各台狗具有公网 IP；要求每台狗能主动连接服务器 SSH 端口。
私有设备登记表示例：
```json
[{"id":"dog-001","name":"机器人 1","remote_port":19011}]
```
从总入口运行 tools/render_cloud_video_fleet.py --registry 私有登记表 --output runtime-private/cloud-video/fleet-generated。
将生成的 nginx.conf 安装为服务器 /etc/nginx/snippets/agx-robot-video.conf，在现有 HTTPS server 中 include。
将生成的 devices.json 和 deploy/cloud-video/fleet.html 分别安装为
/usr/share/nginx/html/agx-robot-video/devices.json 与 index.html。
nginx -t 通过后重载。每台狗必须完成独立通道实测后才标记上线。
公开 JSON 仅含设备 ID 和名称；网页不提供 SSH、添加设备密钥或控制机器人接口。
网页现已提供视频、电量、实时点云、局部/地图位姿与任务状态。详见 ../browser-sdk/ROBOT_API.md；新狗完整部署指令见 ../DEPLOY_NEW_DOG_CODEX.md。

## 现场边界与验证

- 按用户要求，Jetson 的 agx-cloud-video 与 agx-cloud-video-tunnel 已停止并取消开机启动。/gimbal-live/ 转到 /robot-video/；首台底盘独占服务器回环 19011，后续设备分配其他独立端口。禁止在故障时自动回退 Jetson。公网未通时显示离线，不宣称完成端到端上传。
- 容器 DNS 原来使用不可用的 8.8.8.8/8.8.4.4；已在本容器改为经查询验证的 223.5.5.5/114.114.114.114。原配置保存在唯一入口 runtime-private/cloud-video/chassis-resolv-before.txt。
- SIM 联网并不等于能连接指定服务器；若其他网站可访问但服务器端口拒绝，需检查路由器访问控制、SIM 目的地址限制或服务器上游入口。
- 原始 H264 冷启动可能缺关键帧；降级取新 JPEG 帧，不重放旧图。正常流与降级帧率需要分别报告。
- 现场测试记录保存在 runtime-private/cloud-video，包含首次、降级和后续恢复结果。浏览器视觉实测、容器重启自启、公网端到端测试须分别核实，不能用单元测试替代。

2026-12-02 补充诊断：底盘发往服务器 443/65022 的 SYN 收到 TTL=62 的 TCP RST/ACK；TTL=1 探测由网关 192.168.109.1 返回超时，TTL=3 已收到拒绝。该证据表明拒绝发生在登录前，但不能单凭 TTL 确定是哪台设备的规则。服务器核实的公网出口为 36.213.90.15，本机监听和防火墙正常；继续排查需要路由器管理登录或上游协助。

## 多设备 HTTP / WebSocket 接口

同一个视频上传进程通过 tools/robot_gateway.py 增加点云与任务 HTTP、视频与遥测 WebSocket。安装时同步该文件，并在 private/config.json 配置 device_id、api_read_key、api_control_key、nav_credentials_file、action_store。所有密钥独立，幂等 SQLite 位于 private。协议与前端示例见 ../browser-sdk/ROBOT_API.md。新增公网路由仍由 tools/render_cloud_video_fleet.py 生成，不对外暴露任意 ROS 发布能力。任务暂停/恢复使用原厂 tasks/runs/{run_id}/pause|resume，不替换为导航暂停。
