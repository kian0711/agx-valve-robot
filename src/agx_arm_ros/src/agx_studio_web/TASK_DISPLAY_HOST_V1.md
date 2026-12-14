# 可选 Task 展示线程

只供宿主显式装配，导入及构造均不创建线程、绑定端口或消费事件。保持原页面 display_login 注入方式。现有唯一的 DogOpsWeb 由宿主在选择功能时以 report_tasks=True 构造；本模块不创建、关闭或推进该工作流。

```python
from agx_studio_web.gateway_login_v1 import GatewayLogin
from agx_studio_web.task_display_host_v1 import TaskDisplayHost

# 在宿主生命周期代码中，复用同一份 GatewayLogin。
login = GatewayLogin(security, trusted_origin, {"task"})
# 原页面继续使用 display_login=login.verify_login
display = TaskDisplayHost(existing_dog_ops, login, port=display_port)
try:
    display.start()
    bound_port = display.wait_ready(timeout=3)
except (RuntimeError, TimeoutError):
    display.request_close()
    # 记录可选展示不可用，保留旧路径，不重启、不推进任务。

# 在宿主退出时先发出停止请求，再独立处理原有退出流程。
display.request_close()
closed = display.close(timeout=5)
```

- 构造配置异常由宿主在可选分支捕获。port 默认为 0。沿用 GatewayLogin 固定可信来源、verify_login、authenticate、origin_for、wrap，以及 serve_task_display 的 127.0.0.1 绑定。外部 scheme 来自 login.origin，HTTPS 由外部可信代理终止。模块不接管页面、代理或 /control。仅发布任务数据，集成方需独立满足页面的其他模块需求。
- start() 发起单次启动并返回自身。wait_ready(timeout) 供同步生命周期线程取得监听端口，超时会请求停止。事件循环中使用 await display.aready(timeout) 和 await display.aclose(timeout)，或仅调用 request_close()。不得在控制回调中调用阻塞等待。就绪只代表绑定成功，不代表客户端通过核验。
- request_close() 可重复调用，不等待连接、登录或工作流。close(timeout) 返回 True 表示线程已退出，False 表示尚在清理，调用者可稍后再次等待。超时不会强杀线程或改动机械控制。独立事件循环由 asyncio.run 负责回收，已提交的登录检查可能在关停时仍待完成。diagnostics() 仅给出 state、port、alive 和脱敏故障类别。任何已关闭或失败实例均不可重新启动。
- 独立线程与事件循环隔离 I/O 等待，仍与宿主共享进程和 Python 解释器，不保证实时调度。离线验证只测模拟调用者循环与真实临时回环，不启动在役节点或控制服务。
- 在总入口前台写锁内，从本包执行 `python3 -B -m pytest -q -p no:cacheprovider test/test_task_display_host_v1.py`。复用临时登录服务、真实 DogOpsWeb(start_worker=False)、临时任务库与模拟桥接。测试连接只发往临时 IPv4 回环端口。
