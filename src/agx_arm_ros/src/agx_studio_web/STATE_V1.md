# Web v1 离线状态适配

本模块尚未接入宿主。导入时不启动线程、网络、ROS 或任务。运行中的登录、Origin、审计、控制通道和任务轮询保持原样。启动适配前由宿主完成同源、身份和订阅权限检查，输出加 `Cache-Control: no-store`，会话过期关闭连接。禁止把外部请求作为 publish 输入。

## 适配约定

- 在单个事件循环中调用 `StateAdapter.publish(topic, header, data)`，topic 为清单内的相对展示路径。可信发布者传入已验证的 v1 类型。每个来源和序列由一个发布者提供。来源重启更换 instance。诊断按模块和指标分组，媒体按 stream 分组。
- `http("GET", "/api/v1/config")` 返回可用协议版本、模块名、状态 WS 路径。`GET /api/v1/state?modules=arm,gripper` 返回选中模块的快照，省略 modules 返回全部。输入控制主题无读取入口。
- `subscribe("/ws/v1/state", {"type":"subscribe","modules":["arm","task"]})` 为每个已认证连接创建独立游标。首次 pull 取快照，后续在可写时拉取变化，空更新可跳过。连接断开即销毁游标。latest 每来源一份，事件保留最近 16 条。序列号按路径和来源单调递增。浏览器 JSON 的 uint64 均为十进制字符串。
- 浏览器传入 `StateClient` 的 open 必须返回同源 WS，get 必须拒绝 HTTP 错误并返回解析后的 JSON。connect 只发送展示订阅。宿主负责重连退避、登录检查和页面离开时 disconnect。每个显示周期调用 store.expire()，读取 store.read(path, source, series) 并检查 header.valid。ttl(path) 返回展示过期毫秒数，由集成方指定。页面状态不提供任何控制许可。
- 事件缺号触发同模块快照查询。Task 还需提供按 task_id 查询的有界只读 task_status 回调，返回 header、task_id、phase、reason。查询失败显示未知，不代替任务推进或重发命令。Arm 快照不能证明中间事件已全部执行。已知任务的最终结果须按 task_id 单独核对。
- MediaView 使用④ CameraMedia.get(name, live=False) 形状的夹具。subscribe/unsubscribe 只管理可见视图的读取资格，latest_frame 和 photo_frame 原样返回图像及原时间，stream_status 由外部只读缓存提供。宿主在 HTTP 工作线程取图。这里不启动相机、不续租、不编码，也没有集成在用的 web_camera_valve.py。

- 对同一路径、来源、series、实例和同一次 observed_ns，浏览器取“已累计年龄加本地单调经过时间”与“新包年龄”的较大值。HTTP 补查的年龄还要加从发出到接收的等待。相同采样允许更高序号整行替换、不同事件依次通知，不能重新计时。已过期或已标为无效的同次观测保持不可用。零时间戳与回退的采样时间不可用，不覆盖已有计时。服务端以 UINT32_MAX 标记的未知年龄（包括未来时间戳）不能推进采样时间。新观测或新实例独立计时，浏览器时钟不与 Jetson 纳秒时间相减。
- 同一对象断开后立即清空可见行、任务及待处理请求，保留来源实例和采样计时以识别重连快照。任务流仍按全局序号检测缺口，按 task_id 分开累计年龄。任务计时最多保留 256 个键，与上游默认投影容量一致。重新装配整个页面或记录被淘汰后，首次接收只能依赖服务端年龄与已知的本地等待。

## 离线验证

从 agx_studio_web 包目录运行 `python3 -B test/test_state_v1.py -v` 和 `node --test test/test_state_v1.mjs test/test_observation_age_v1.mjs`。Node 通过 Python 夹具获取真实序列化输出，不访问网络。时序模拟采用同一虚拟时钟，20 Hz 数据源、20 至 45 ms 合成链路延迟、60 Hz 显示。生产端保留源年龄并补计本地等待，未校准的跨机时钟不能直接相减。模拟结果不代表设备实测。

可设置 WEB_DELAY_TRACE 为本地合成回放 JSON 的路径，单独运行 `node --test test/test_observation_age_v1.mjs` 核对 0、15、220、221、249 ms 的到达和过期顺序。未提供文件时使用相同时序的内置数据，不依赖现场日志。
