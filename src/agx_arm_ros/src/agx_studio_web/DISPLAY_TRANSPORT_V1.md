# Web v1 展示传输的离线接入约定

`agx_studio_web.display_transport_v1.DisplayTransport` 是一个只处理 HTTP 和 WebSocket 的 ASGI 应用。它只依赖标准库和已有的 StateAdapter。导入和构造均不监听端口，不创建会话或数据源。使用前须由集成方完成真实来源、认证、审计、超时和路由接线。

```python
app = DisplayTransport(state, authenticate=lookup, origin_for=trusted_origin,
                       clock=time.monotonic, interval=0.05, timeout=2.0)
await app(scope, receive, send)
```

- `lookup(scope) -> Grant(session, frozenset(modules), expires_at) | None` 同步读取授权。session 是宿主内部的会话标识，expires_at 使用本机单调秒。回调不得更新会话有效期。权限按本机整模块授予，task 包含该设备的任务展示和按 task_id 补查。需要更细权限时应由宿主分区或拒绝授权。不要混用不同设备的状态缓存。
- `trusted_origin(scope) -> str` 从可信宿主配置取唯一公网页面来源，例如 `https://studio.example`。不得回显客户端 Origin、Host 或未经验证的转发头。宿主须按可信代理配置提供外部 scheme 和 Host。WS 严格要求 Origin，GET 省略 Origin 时仅接受带有 same-origin 取件元数据的请求。任一回调缺失或异常均拒绝。
- 请求范围为 `GET /api/v1/config`、`GET /api/v1/state` 和 `WS /ws/v1/state`。未传 modules 时仅返回已授权模块。任务补查使用 `?modules=task&task_id=...`。所有 HTTP 应答禁止缓存。状态鉴权失败返回 401，来源或权限不符返回 403。握手前拒绝由 ASGI 宿主转换为 HTTP 拒绝，握手后对应 4401、4403。
- 每连接只接受一次 `{"type":"subscribe","modules":["arm","task"]}`，先发 snapshot，再按可写状态取 update。不提供任何心跳续租、控制或任务推进。每次调度复核授权，失效则关闭。断开会取消接收与待写任务并释放游标。只有一个发送操作在途，过慢关闭码为 1013。底层 ASGI send 必须支持取消和真实流量控制，宿主还须限制帧大小与内部缓冲。订阅请求上限 4096 字节，序列化的发送包上限 256 KiB。
- 同一事件循环维护 StateAdapter。授权回调和 task_status 均须是耗时有界的本地只读查询，勿阻塞事件循环。状态按源保留最新值，事件最多留 16 条。浏览器 StateClient 查缺后按模块补查，迟到的结果不覆盖新状态。仍按 STATE_V1.md 的有效性和序号规则展示。
- 包目录运行 `python3 -B test/test_display_transport_v1.py -v` 与 `node --test test/test_display_transport_v1.mjs`。前者直接驱动 ASGI 消息，后者将相同传输层生成的包交给现有浏览器客户端。模拟不测真实网络延迟、登录网关或实际设备。
