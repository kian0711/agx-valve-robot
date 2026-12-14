# Studio 只读区域（默认关闭）

本次仅在隔离测试中装配。ValveWebNode 新增两个仅限关键字的参数 `display_v1=False, display_login=None`。默认不导入展示装配模块，不注册资源读取，原 /studio 字节保持不变。保持既有安全反馈、轮询、控制与 /control 路径。

- 显式启用须同时提供 `display_v1=True` 与线程安全、耗时有界的 `display_login(headers) -> bool`。宿主将该回调绑定至当前登录系统的只读身份核验。只有严格返回 True 才可读取脚本。不得使用会续期的 WebSecurity.authenticate 作为回调。未提供核验时报错。禁止记录请求凭据。
- 独立区域插在检测数据前，缺少唯一定位标记时保持原页面。浏览器通过 `mountStudioDisplay({page = window, taskIds = []} = {})` 装配。重复调用返回同一 handle。宿主可在会话撤销时调用 revoke()，移除组件时调用 unmount()。默认不固定任务 ID。仅授予 ["task"] 时只订阅任务，默认显示最新任务 ID 与阶段，失效显示未知，不显示机械臂或夹爪。完整模式维持原有三模块校验。显式 ID 由宿主指定，页面不推进任务。
- 资源只允许 /studio/display-v1/ 下的 studio_display_v1.mjs、display_panel_v1.mjs、watched_tasks_v1.mjs 和 state_v1.mjs，不接受查询串或任意文件名。沿用 WebSecurity 来源名单，要求 Host 匹配，存在 Origin 时必须匹配，省略 Origin 仅接受 Sec-Fetch-Site 为 same-origin 的请求。重复凭据或来源字段拒绝。成功返回 text/javascript、no-store 和 nosniff。使用已有 static_text 从包资源加载，未来启用前须确认这四个文件已随包安装。
- 每次进入或重连以同源、禁止缓存、手动处理重定向的 GET /api/v1/config 校验登录。仅接受 200 application/json，单次交给 mountDisplay 校验版本、模块与路径。拒绝登录 HTML、401/403 和重定向，不轮询、不触发续期。沿用 DISPLAY_PANEL_V1.md 生命周期。展示内容不能授权或替代安全反馈。
- 真实会话只读核验、/api/v1/config、/api/v1/state、/ws/v1/state 和代理路径由集成方提供。仅在完成接线并明确授权后才启用。本次不安装、不启用。
- 在总入口前台锁内从本包运行 `python3 -B test/test_studio_display_v1.py -v` 与 `node --test test/test_studio_display_v1.mjs`。用真实处理器、模板和安全渲染，在内存中替代设备相关的位姿加载和会话查询。可设置 WEB_TEST_TREE=index 或 Git 树引用核对宿主和资源。Node 加载处理器实际返回的模块文本，模拟页面与连接。仅任务用例还通过 task_only_display_fixture.py 从临时登录网关、真实 TaskDisplayHost 和模拟桥接的 DogOpsWeb 获取回环配置与 WebSocket 包，再交给页面 JS 回放。
