# Web v1 任务源可选装配

只接收宿主唯一的、已启用 report_tasks 的 DogOpsWeb 实例。模块不创建工作流、线程或硬件桥接，不调用 poll、confirm、cancel 或任务推进接口。未修改默认宿主。

```python
from agx_studio_web.task_display_v1 import serve_task_display

async with serve_task_display(
    existing_dog_ops, authenticate=login.authenticate, origin_for=login.origin_for,
    wrap=login.wrap, port=0, scheme="http",
) as display:
    port = display.port
    metrics = display.diagnostics()
    await finished.wait()
```

- authenticate(scope) 同步返回现有 Grant 或 None，origin_for(scope) 提供固定来源，二者必须注入。可选 wrap(transport) 接受原始 DisplayTransport，返回外层 ASGI 应用。若网关依赖异步核验则必须传入 wrap。本装配仅发布任务数据，宿主按实际权限授予模块，不从请求推断登录或来源。监听方式同 DISPLAY_HOST_V1.md。
- 默认 interval=0.05 秒，timeout=2 秒。单一事件循环在启动、定时及已授权订阅和状态查询时交接已有队列，单批最多发布最新 64 条。每个 feed 在本进程内同时只允许一个装配。StateAdapter 保留最近 16 条任务事件，首帧只发最新值，断线重连不回放命令。监听器销毁时不回填已消费历史，重新装配后若没有新事件，首帧可为空，已知 ID 可独立补查。
- 任务序号跨 ID 共享，事件缺口后由客户端对全部关注 ID 分别 GET /api/v1/state?modules=task&task_id=...。仅使用返回的 task 对应该 ID，items 可能属于其他任务。取消未经确认保持 unknown/stop_unconfirmed，删除发 unknown/deleted，删除后的补查返回 503。禁止将缺失解释为已完成或已停稳。
- 同循环调用 diagnostics() 查看最近一次 feed 统计、已发布序号和计数。source.dropped 是交接队列累计淘汰，source.errors 是上游投影错误，local_dropped 是本装配额外截断。source_missed 记录全局序号缺口（包含接管前历史或未投影跳号），client_missed 记录各订阅窗口累计缺口，两者不能相加。lookups/misses 为按 ID 查询和未命中，无法判断某次查询的客户端动机。slow_clients 与 subscribe_timeouts 区分发送退压和未订阅超时。零值可能省略。日志只包含生命周期及汇总计数，不输出凭据、任务内容、ID 或异常原文。
- 在总入口锁内从本包运行 `python3 -B test/test_task_display_v1.py -v`。另加 `--bench` 代替 -v 可测同进程回环。每轮 60 个 20 Hz 模拟创建请求，真实临时文件持久化，观测时间来自提交保存前的单调时间戳，终点为客户端收到并解析 WS 数据。CPU 按进程时间除墙钟时间计算，100% 表示一个逻辑核。扣除同步生产函数时间的余量仍含客户端、事件循环和测试代码。未测浏览器绘制、生产登录或外部网络。
