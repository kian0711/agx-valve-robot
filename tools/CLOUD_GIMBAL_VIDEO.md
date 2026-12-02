# 公网服务器读取云台实时视频

唯一源码入口仍为 /home/dog/agx_arm；不能从服务器安装目录反向研发。
链路：云台原有 WebRTC（不可解码时降级为只读 JPEG 连续取帧）→ 底盘容器按需只读 MJPEG 桥 → SSH 加密反向通道 → 服务器回环 HTTP。
云台控制端口 9014 不参与转发。服务器视频入口仍只监听回环端口；底盘另提供局域网只读预览，公网浏览器观看通过现有 nginx HTTPS 入口，数据库与 SSH 全局配置不变。

## 服务器程序使用

在已接入的公网服务器本机读取：

- 实时 MJPEG：http://127.0.0.1:19011/stream.mjpg
- 单张 JPEG：http://127.0.0.1:19011/snapshot.jpg
- 只读状态：http://127.0.0.1:19011/healthz
- 简单 HTML 播放页：http://127.0.0.1:19011/

这是服务器本机地址，不能直接在另一台电脑浏览器里输入公网 IP 加 19011 访问。
要在自己电脑观看，可建立本地 SSH 转发（服务器地址、用户和 SSH 端口以现场配置为准）：

```bash
ssh -N -L 19011:127.0.0.1:19011 -p <SSH端口> <用户>@<服务器地址>
```

然后打开本机 http://127.0.0.1:19011/。公网观看已通过下面的 HTTPS 入口提供，不直接开放 19011。

服务器有 OpenCV 时：

```python
import cv2
cap = cv2.VideoCapture("http://127.0.0.1:19011/stream.mjpg")
try:
    while True:
        ok, frame = cap.read()
        if not ok:
            break  # 连接失败时由调用方退避重连，不能复用上一帧冒充实时画面。
        # 在此处理 frame
finally:
    cap.release()
```

无第三方依赖的连续帧检查：python /var/lib/agx-video/read_video.py。
示例只读取视频；不控制云台或机械臂。首次接入会协商视频并在缺关键帧时降级取帧，调用方建议设置至少 50 秒读取超时；断流后退避重连。

服务器当前为 CentOS 7，自带 Python 2 也可运行此探针。

## 运行与边界

- Jetson 的 agx-cloud-video.service、agx-cloud-video-tunnel.service 已停止并取消开机启动，视频运行链路禁止依赖 Jetson。
- 底盘运行依赖安装于 /root/agx-video-upload/.venv，源码仍仅在统一入口维护；容器安装与自启边界见 deploy/cloud-video/chassis/README.md。
- healthz 的 source_mode=webrtc 表示原生实时流，snapshot-fallback 表示新鲜 JPEG 连续取帧降级；源流恢复后自动切回。旧 Jetson 链路曾测得约 5.5–5.7 fps；当前底盘容器 50 帧采样约 3.47 fps，降级采样约 0.56–0.61 fps。底盘公网连接尚未通过，不能用历史 Jetson 帧率代替底盘实测结果。
- 默认宽度上限 640、JPEG 质量 70、编码上限 10 fps；实际帧率取决于视频源和网络。
- H264 冷启动解码等待期间请求 RTCP 关键帧，保持同一视频会话；不会重发云台运动。使用当前 aiortc 1.15 的 PLI 接口，升级依赖后需复测。
- 最多 4 个读者，共享一个接收器和最新帧；慢读者超时断开，不积压视频。
- 最后一个读者离开 30 秒后关闭 WebRTC；宽限期结束后不取流。
- 无新鲜画面时返回 503 或结束流；healthz 的 idle/fresh=false 在无人读取时正常。
- 首台底盘使用专用 SSH 账号 agxdog001；运行密钥与固定主机公钥在容器 private 目录，研发入口 runtime-private 保存部署与诊断记录。旧 agxvideo 账号不再承担运行转发。
- 服务器 authorized_keys 禁止终端、代理转发、X11 和 shell 命令，并限制本地转发目的；服务器 GatewayPorts=no 保证反向监听在回环地址。
- SSH 保活 15 秒、3 次失败后退出，底盘运行循环等待 15 秒后重连；服务进程自动重启不等于已验证整机重启。

服务的修改、安装、重启和 Git 操作均须持有总入口写锁。
底盘只读检查使用 supervisorctl status 和 healthz；Jetson systemctl 仅核实旧服务保持停用。
底盘上传进程由容器 supervisord 管理；Jetson 两个旧视频服务保持 disabled/inactive，不改现有机器人控制服务。

## 验证

```bash
/home/dog/arm-video-rtc/.venv/bin/python -B tools/test_cloud_gimbal_video.py -v
```

覆盖按需启动/自动空闲/重新连接、过期帧拒绝、连续序号、客户端释放与数量上限、无控制接口以及固定 SSH 主机校验和回环转发参数。
现场实测和重连检查结果保存在 runtime-private/cloud-video，不提交画面或私钥。

协议参考：[OpenSSH 转发](https://man.openbsd.org/ssh.1)、[aiohttp MJPEG 流](https://docs.aiohttp.org/en/stable/multipart.html)。


## 公网浏览器观看

当前入口：https://market.safeprohrs.com/robot-video/ （无需 SSH）；原 /gimbal-live/ 自动转入此设备页。
这是按用户要求提供的公开只读链接，持有链接即可观看，不依赖登录。
页面与流均使用 HTTPS；设备页按设备 ID 访问只读视频和 healthz，原 /gimbal-live/stream.mjpg 保留为首台底盘的兼容地址。底盘上传通道未接通时显示离线，不回退旧 Jetson 视频。
本机程序继续使用回环地址。所有读者共享最多 4 路读取配额。
设备页每 5 秒刷新链路状态，提供观看和停止按钮；视频失败后可手动点击观看重试。

设备页源码及安装位置见 deploy/cloud-video/chassis/README.md。旧单设备入口的兼容源码：
- deploy/cloud-video/index.html：保留的历史单设备观看页，当前入口已跳转设备页。
- deploy/cloud-video/nginx-locations.conf：现有 HTTPS server 块内的 location 配置。

服务器安装位置：
- /usr/share/nginx/html/agx-cloud-video/index.html
- /etc/nginx/snippets/agx-cloud-video.conf
- /etc/nginx/conf.d/market.conf 的 443 server 块仅增加 include /etc/nginx/snippets/agx-cloud-video.conf;

后续部署仍在总入口锁内：将上述两份源码同步到对应安装路径，执行 nginx -t 成功后再 systemctl reload nginx。
配置关闭视频响应缓存与缓冲，保留现有域名证书；HTTP 仍按原站点配置跳转 HTTPS。
撤回入口只删除该 include 并验证、重载 nginx；不会停止服务器本机视频读取。
旧站点配置备份在 runtime-private/cloud-video/market-nginx-before-public.conf，不提交。
参考：[nginx 响应缓冲](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_buffering)。
