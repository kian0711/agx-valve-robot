# 公网服务器读取云台实时视频

唯一源码入口仍为 /home/dog/agx_arm；不能从服务器安装目录反向研发。
链路：云台原有 WebRTC（不可解码时降级为只读 JPEG 连续取帧）→ Jetson 按需只读 MJPEG 桥 → SSH 加密反向通道 → 服务器回环 HTTP。
云台控制端口 9014 不参与转发。视频桥仍只监听回环端口；公网浏览器观看通过现有 nginx HTTPS 入口，数据库与 SSH 全局配置不变。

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

- Jetson 的 agx-cloud-video.service、agx-cloud-video-tunnel.service 均设置开机启动。
- 使用现有 /home/dog/arm-video-rtc/.venv；不新增源码副本。
- healthz 的 source_mode=webrtc 表示原生实时流，snapshot-fallback 表示新鲜 JPEG 连续取帧降级；源流恢复后自动切回。实测正常 WebRTC 约 5.5–5.7 fps；厂家 H264 冷启动缺关键帧时降级约 1 fps，首次出图约 2.2 秒，不应将降级预览称为满帧率视频。
- 默认宽度上限 640、JPEG 质量 70、编码上限 10 fps；实际帧率取决于视频源和网络。
- H264 冷启动解码等待期间请求 RTCP 关键帧，保持同一视频会话；不会重发云台运动。使用当前 aiortc 1.15 的 PLI 接口，升级依赖后需复测。
- 最多 4 个读者，共享一个接收器和最新帧；慢读者超时断开，不积压视频。
- 最后一个读者离开 30 秒后关闭 WebRTC；宽限期结束后不取流。
- 无新鲜画面时返回 503 或结束流；healthz 的 idle/fresh=false 在无人读取时正常。
- 专用 SSH 服务账号 agxvideo 无交互 shell；专用密钥、固定主机公钥及现场地址配置均仅放 runtime-private/cloud-video。
- 服务器 authorized_keys 禁止终端、代理转发、X11 和 shell 命令，并限制本地转发目的；服务器 GatewayPorts=no 保证反向监听在回环地址。
- SSH 保活 15 秒、3 次失败后退出，systemd 5 秒后重连；服务进程自动重启不等于已验证整机重启。

服务的修改、安装、重启和 Git 操作均须持有总入口写锁。
只读检查可用 systemctl --user status 和 healthz。
停止传输时停止 agx-cloud-video-tunnel.service；停用开机启动时同时 disable 两个新增服务，不改现有机器人服务。

## 验证

```bash
/home/dog/arm-video-rtc/.venv/bin/python -B tools/test_cloud_gimbal_video.py -v
```

覆盖按需启动/自动空闲/重新连接、过期帧拒绝、连续序号、客户端释放与数量上限、无控制接口以及固定 SSH 主机校验和回环转发参数。
现场实测和重连检查结果保存在 runtime-private/cloud-video，不提交画面或私钥。

协议参考：[OpenSSH 转发](https://man.openbsd.org/ssh.1)、[aiohttp MJPEG 流](https://docs.aiohttp.org/en/stable/multipart.html)。


## 公网浏览器观看

当前入口：https://market.safeprohrs.com/gimbal-live/ （无需 SSH）
这是按用户要求提供的公开只读链接，持有链接即可观看，不依赖登录。
页面与流均使用 HTTPS；仅开放观看页和 stream.mjpg，其他子路径返回 404，写入方法拒绝。
本机程序继续使用回环地址。所有读者共享最多 4 路读取配额。
页面提供重新连接与暂停；加载失败时 5 秒重试，画面停止更新时可手动重新连接。

唯一源码：
- deploy/cloud-video/index.html：观看页。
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
