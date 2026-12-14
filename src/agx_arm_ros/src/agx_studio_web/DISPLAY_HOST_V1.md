# v1 展示回环宿主

本模块只承载现有 DisplayTransport。导入不监听，显式进入异步上下文才绑定 IPv4 127.0.0.1。默认端口 0 由系统临时分配。返回 websockets.asyncio.server.Server，退出时停止接收、关闭连接并等待任务清理。

```python
from agx_studio_web.display_host_v1 import serve_display
from agx_studio_web.display_transport_v1 import DisplayTransport

app = DisplayTransport(state, authenticate=lookup, origin_for=trusted_origin)
async with serve_display(app, port=0, scheme="http") as server:
    port = server.sockets[0].getsockname()[1]
    # 在本事件循环中提供可信的预配置来源、登录核验和状态更新。
    await finished.wait()
```

- 仅支持同端口 HTTP/1.1 无请求体 GET /api/v1/config、GET /api/v1/state 及 WS /ws/v1/state。每次 HTTP 响应关闭连接，保留 ASGI 的 no-store、状态码和 JSON。非 GET、非法 HTTP 等可能由 websockets 在 ASGI 前直接断开。不是通用 ASGI 服务器，不支持上传、流式 HTTP、TLS、控制通道或静态资源。
- scheme 是宿主配置的外部 http 或 https，对应 WS 的 ws 或 wss。传入 https 不启用 TLS。仅受信任的 TLS 终止代理场景才应这样配置。原样传递解析后的 Host、Origin、Cookie、Sec-Fetch-* 值及查询字节。重复来源证据由 DisplayTransport 拒绝，重复 Cookie 或其他取件元数据直接拒绝。不接收 Forwarded 或 X-Forwarded-* 作为身份或来源，不发送协议调试日志。宿主不得记录原始请求、scope 或凭据。
- 回环不代表已认证。实际登录、会话有效期、可信页面来源、模块授权、审计、状态源和代理路由均由宿主装配。遵循 DISPLAY_TRANSPORT_V1.md。单次 ASGI 调用从握手延续至断开。握手前拒绝返回 HTTP 401/403，升级后沿用 4401/4403。无续期、控制或任务动作。
- websockets 16.1 负责重组及限制 4096 字节入站消息，帧队列高水位 2，写高水位 16 KiB，禁用压缩和定时 ping。直接等待底层 send，不另设发送队列。ASGI 保留单次在途发送和超时策略。客户端停止读取时服务端尝试以 1013 关闭，链路阻塞时客户端未必收到关闭帧。
- 在总入口锁内从本包运行 `python3 -B test/test_display_host_v1.py -v`。测试使用模拟登录、真实状态适配与传输、临时回环连接。无真实代理、登录系统、生产服务或设备依赖。
