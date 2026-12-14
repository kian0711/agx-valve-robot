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

## 现场维护命令

在 Jetson 的 /home/dog/agx_arm 下执行。先关闭控制页面并确保无人操作、无任务、设备空闲。第一条命令仅在私有目录生成检查文件，不重载服务。它会将站点的测试监听改为回环高端口并关闭测试访问日志，分别检查已配置且本机在用的内网来源。第二条仅在现场维护窗口运行，按提示输入一个完整来源和本机 sudo 密码。

```sh
python3 tools/project_entry.py --reason "预检只读任务展示" run -- python3 -B tools/deploy_task_display.py
python3 tools/project_entry.py --reason "启用只读任务展示" run -- python3 -B tools/deploy_task_display.py --apply
```

启用会重启登录服务，原浏览器会话将失效。脚本检查连接和设备空闲状态，通过 tools/reload_runtime.py 保护 Web 重载。确认回环 18477 由同一个 Web 进程持有且匿名请求被拒绝后，才替换站点配置并执行正式 nginx -t 和重载。四条路由只允许所选主机。现场须重新登录，在同源 Studio 确认任务状态更新、会话失效后停止更新，并复核其他控制页面。匿名检查不能替代上述验收。

原始站点和候选配置保存在输出的 runtime-private 私有目录。切换异常时脚本尝试恢复仍与候选内容一致的站点并撤销本次 66-task-display.conf。若配置被另行修改或系统权限失效，先核对差异，切勿直接覆盖。登录会话无法恢复。Web 进程可能仍保留回环监听或维护暂停，须在统一写锁内检查现场状态和暂停记录后再安排受保护的恢复，不自动重试设备相关重启。

如需为当前局域网地址单独授权只读展示，使用同一维护入口，并在脚本参数中明确添加 `--display-only --origin http://<本机局域网IPv4地址>`。部署器仅接受本机正在使用的私网地址。独立的 AGX_TASK_DISPLAY_ONLY_ORIGIN 必须与展示来源完全一致，既有 Web 控制白名单保持原样。仍须经过登录校验、来源检查和任务模块授权。地址发生变化时需重新核对。

若登录和 Web 已运行新版本，但站点与服务配置已撤回，可在统一写锁内给原命令增加 `--resume-proxy`。必须同时指定独立只读入口及原地址。先省略 `--apply` 做预检。续接会核对登录进程启动时间、运行时来源、回环监听归属及匿名拒绝，只恢复缺失的配置并重载 Nginx，保留登录会话和 Web 进程。遇到持续连接、设备忙、来源改变或站点已更新时停止。
