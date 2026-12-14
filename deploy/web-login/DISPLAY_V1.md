# Studio v1 只读登录与代理接入

可选集成，默认不启动。旧页面、控制套接字和登录路径继续使用现行配置。以下组件须在同一台 Jetson 的同一单调时钟域运行。

1. 登录服务仍在回环 8098 提供内部 /check。成功返回 204 和本次会话既有的单调时钟到期值，失败返回 401。不得公开内部路径。服务重启会丢失内存会话，须在没有操作者及活动任务的维护窗口安排。未升级的网关缺少到期头，v1 会拒绝访问。
2. 从已配置的 public_origins 中明确选定本次启用的单一来源，只授权已有真实数据的模块。若另有 Studio 内层登录要求，适配器拒绝启用。沿用现有展示页面、宿主与独立回环服务，向页面传入 verify_login，向 DisplayTransport 传入 authenticate 和 origin_for，监听前用 wrap 包装。不得从 Host 或转发头生成可信来源。
3. deploy/nginx/display-v1.locations.conf.in 是可选片段。在现役虚拟主机的 server 内使用，保留主机、来源检查、登录子请求和升级映射。将 @DISPLAY_PORT@ 替换为宿主的实际回环端口，验证完整代理配置后方可引入。不得用示例主配置覆盖现场文件。配置和状态路径不重定向到登录 HTML，静态模块保留浏览器来源证据。只有既有窗口内按验收流程完成同源浏览器和失效验证后才能开放。
4. 回退时关闭展示入口，撤销四处新增路由，停止独立展示监听。网关的附加响应头兼容旧调用者，避免为其单独重启。退出过程不调用工作流或控制接口。

```python
login = GatewayLogin(security, trusted_origin, {"task"})
async with serve_task_display(dog_ops, port=display_port, scheme=public_scheme,
                              authenticate=login.authenticate, origin_for=login.origin_for,
                              wrap=login.wrap) as display:
    await shutdown.wait()
# StudioDisplay(security, login.verify_login)
```

只转发单一 HRSRobotSession。每个 HTTP 请求单独核验，WebSocket 每 0.5 秒异步复核。每次本地授权最迟在核验开始后 1 秒或原会话到期时失效，以较早者为准。以登录服务的会话表为准，删除浏览器 Cookie 本身不会撤销已有连接。网关响应超时或容量耗尽时拒绝新授权，展示推送不调用控制链的续期接口。旧会话撤销到实际断开存在复核与调度延迟。
