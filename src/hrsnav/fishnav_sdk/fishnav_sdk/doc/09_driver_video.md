# 09 驱动视频与云台

说明：USB 摄像头和云台视频函数面向视频获取、截图、录像和云台控制。

### `UsbCameraWebRTCClient`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient` |
| 函数原型 | `UsbCameraWebRTCClient(host: str | None = None, *, port: int = 9003, timeout: float | None = None)` |
| 功能概述 | 创建 USB 摄像头视频客户端。 |
| 参数 | `host`：驱动所在主机；不传则使用 SDK 默认目标。 默认 `None`。<br>`port`：端口号。 默认 `9003`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。 |
| 返回值 | 返回 USB 摄像头客户端对象。 |
| 备注 | 一般只需要传 host；不传时使用 SDK 默认目标。 |

### `UsbCameraWebRTCClient.offer`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.offer` |
| 函数原型 | `UsbCameraWebRTCClient.offer(sdp: str, offer_type: str = 'offer') -> dict[str, Any]` |
| 功能概述 | 提交 USB 摄像头视频连接请求，并返回连接应答。 |
| 参数 | `sdp`：视频连接协商字符串。<br>`offer_type`：连接请求类型；一般保持默认值。 默认 `'offer'`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.recv_webrtc_frame`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.recv_webrtc_frame` |
| 函数原型 | `UsbCameraWebRTCClient.recv_webrtc_frame(*, timeout: float | None = 10.0, **receiver_kwargs: Any) -> Any` |
| 功能概述 | 接收一帧 USB 摄像头视频。 |
| 参数 | `timeout`：超时时间，单位秒；不传则使用默认值。 默认 `10.0`。<br>`**receiver_kwargs`：视频接收附加选项；一般无需传入。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.webrtc_frames`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.webrtc_frames` |
| 函数原型 | `UsbCameraWebRTCClient.webrtc_frames(*, count: int | None = None, timeout: float | None = None, **receiver_kwargs: Any) -> AsyncIterator[Any]` |
| 功能概述 | 持续接收 USB 摄像头视频帧。 |
| 参数 | `count`：接收数量；不传表示持续接收。 默认 `None`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。<br>`**receiver_kwargs`：视频接收附加选项；一般无需传入。 |
| 返回值 | 返回可迭代对象，可逐条读取数据。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.save_webrtc_frame_async`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.save_webrtc_frame_async` |
| 函数原型 | `UsbCameraWebRTCClient.save_webrtc_frame_async(target: str | os.PathLike[str], *, timeout: float | None = 10.0, **receiver_kwargs: Any) -> str` |
| 功能概述 | 异步接收一帧 USB 摄像头视频并保存为图片。 |
| 参数 | `target`：本地保存路径。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `10.0`。<br>`**receiver_kwargs`：视频接收附加选项；一般无需传入。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.save_webrtc_frame`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.save_webrtc_frame` |
| 函数原型 | `UsbCameraWebRTCClient.save_webrtc_frame(target: str | os.PathLike[str], *, timeout: float | None = 10.0, **receiver_kwargs: Any) -> str` |
| 功能概述 | 接收一帧 USB 摄像头视频并保存为图片。 |
| 参数 | `target`：本地保存路径。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `10.0`。<br>`**receiver_kwargs`：视频接收附加选项；一般无需传入。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.snapshot`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.snapshot` |
| 函数原型 | `UsbCameraWebRTCClient.snapshot() -> bytes` |
| 功能概述 | 获取 USB 摄像头当前截图。 |
| 参数 | 无 |
| 返回值 | 返回二进制数据。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.save_snapshot`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.save_snapshot` |
| 函数原型 | `UsbCameraWebRTCClient.save_snapshot(target: str | os.PathLike[str]) -> str` |
| 功能概述 | 获取 USB 摄像头截图并保存到本地。 |
| 参数 | `target`：本地保存路径。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.status`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.status` |
| 函数原型 | `UsbCameraWebRTCClient.status() -> Any` |
| 功能概述 | 获取 USB 摄像头驱动状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.recording_start`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.recording_start` |
| 函数原型 | `UsbCameraWebRTCClient.recording_start(output_path: str) -> Any` |
| 功能概述 | 开始 USB 摄像头录像。 |
| 参数 | `output_path`：录像输出路径。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.recording_stop`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.recording_stop` |
| 函数原型 | `UsbCameraWebRTCClient.recording_stop() -> Any` |
| 功能概述 | 停止 USB 摄像头录像。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.recording_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.recording_status` |
| 函数原型 | `UsbCameraWebRTCClient.recording_status() -> Any` |
| 功能概述 | 获取 USB 摄像头录像状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `UsbCameraWebRTCClient.export_recent`

| 项目 | 内容 |
|---|---|
| 函数名 | `UsbCameraWebRTCClient.export_recent` |
| 函数原型 | `UsbCameraWebRTCClient.export_recent(output_path: str, duration_ms: int) -> Any` |
| 功能概述 | 导出 USB 摄像头最近一段录像。 |
| 参数 | `output_path`：录像输出路径。<br>`duration_ms`：导出时长，单位毫秒。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端 USB 摄像头驱动正在运行。 |

### `GimbalWebRTCClient`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient` |
| 函数原型 | `GimbalWebRTCClient(host: str | None = None, *, raw_port: int = 9011, ir_port: int = 9012, api_port: int = 9014, timeout: float | None = None)` |
| 功能概述 | 创建云台视频与控制客户端。 |
| 参数 | `host`：驱动所在主机；不传则使用 SDK 默认目标。 默认 `None`。<br>`raw_port`：可见光视频端口。 默认 `9011`。<br>`ir_port`：红外视频端口。 默认 `9012`。<br>`api_port`：云台控制端口。 默认 `9014`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。 |
| 返回值 | 返回云台客户端对象。 |
| 备注 | raw 表示可见光视频，ir 表示红外视频。 |

### `GimbalWebRTCClient.offer`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.offer` |
| 函数原型 | `GimbalWebRTCClient.offer(stream: str, sdp: str, offer_type: str = 'offer') -> dict[str, Any]` |
| 功能概述 | 提交云台指定视频流的连接请求，并返回连接应答。 |
| 参数 | `stream`：视频流类型：raw 表示可见光，ir 表示红外。<br>`sdp`：视频连接协商字符串。<br>`offer_type`：连接请求类型；一般保持默认值。 默认 `'offer'`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.raw_offer`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.raw_offer` |
| 函数原型 | `GimbalWebRTCClient.raw_offer(sdp: str, offer_type: str = 'offer') -> dict[str, Any]` |
| 功能概述 | 提交云台可见光视频连接请求，并返回连接应答。 |
| 参数 | `sdp`：视频连接协商字符串。<br>`offer_type`：连接请求类型；一般保持默认值。 默认 `'offer'`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.ir_offer`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.ir_offer` |
| 函数原型 | `GimbalWebRTCClient.ir_offer(sdp: str, offer_type: str = 'offer') -> dict[str, Any]` |
| 功能概述 | 提交云台红外视频连接请求，并返回连接应答。 |
| 参数 | `sdp`：视频连接协商字符串。<br>`offer_type`：连接请求类型；一般保持默认值。 默认 `'offer'`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.recv_webrtc_frame`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.recv_webrtc_frame` |
| 函数原型 | `GimbalWebRTCClient.recv_webrtc_frame(stream: str = 'raw', *, timeout: float | None = 10.0, **receiver_kwargs: Any) -> Any` |
| 功能概述 | 接收一帧云台视频。 |
| 参数 | `stream`：视频流类型：raw 表示可见光，ir 表示红外。 默认 `'raw'`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `10.0`。<br>`**receiver_kwargs`：视频接收附加选项；一般无需传入。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.webrtc_frames`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.webrtc_frames` |
| 函数原型 | `GimbalWebRTCClient.webrtc_frames(stream: str = 'raw', *, count: int | None = None, timeout: float | None = None, **receiver_kwargs: Any) -> AsyncIterator[Any]` |
| 功能概述 | 持续接收云台视频帧。 |
| 参数 | `stream`：视频流类型：raw 表示可见光，ir 表示红外。 默认 `'raw'`。<br>`count`：接收数量；不传表示持续接收。 默认 `None`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。<br>`**receiver_kwargs`：视频接收附加选项；一般无需传入。 |
| 返回值 | 返回可迭代对象，可逐条读取数据。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.save_webrtc_frame_async`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.save_webrtc_frame_async` |
| 函数原型 | `GimbalWebRTCClient.save_webrtc_frame_async(target: str | os.PathLike[str], *, stream: str = 'raw', timeout: float | None = 10.0, **receiver_kwargs: Any) -> str` |
| 功能概述 | 异步接收一帧云台视频并保存为图片。 |
| 参数 | `target`：本地保存路径。<br>`stream`：视频流类型：raw 表示可见光，ir 表示红外。 默认 `'raw'`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `10.0`。<br>`**receiver_kwargs`：视频接收附加选项；一般无需传入。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.save_webrtc_frame`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.save_webrtc_frame` |
| 函数原型 | `GimbalWebRTCClient.save_webrtc_frame(target: str | os.PathLike[str], *, stream: str = 'raw', timeout: float | None = 10.0, **receiver_kwargs: Any) -> str` |
| 功能概述 | 接收一帧云台视频并保存为图片。 |
| 参数 | `target`：本地保存路径。<br>`stream`：视频流类型：raw 表示可见光，ir 表示红外。 默认 `'raw'`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `10.0`。<br>`**receiver_kwargs`：视频接收附加选项；一般无需传入。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.control`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.control` |
| 函数原型 | `GimbalWebRTCClient.control(yaw: int = 0, pitch: int = 0) -> Any` |
| 功能概述 | 按 yaw 和 pitch 控制云台运动。 |
| 参数 | `yaw`：云台水平角度或运动控制量。 默认 `0`。<br>`pitch`：云台俯仰角度或运动控制量。 默认 `0`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.stop`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.stop` |
| 函数原型 | `GimbalWebRTCClient.stop() -> Any` |
| 功能概述 | 停止云台运动。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.center`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.center` |
| 函数原型 | `GimbalWebRTCClient.center() -> Any` |
| 功能概述 | 控制云台回中。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.zoom_in`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.zoom_in` |
| 函数原型 | `GimbalWebRTCClient.zoom_in() -> Any` |
| 功能概述 | 控制云台镜头放大。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.zoom_out`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.zoom_out` |
| 函数原型 | `GimbalWebRTCClient.zoom_out() -> Any` |
| 功能概述 | 控制云台镜头缩小。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.zoom_to`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.zoom_to` |
| 函数原型 | `GimbalWebRTCClient.zoom_to(zoom: str) -> Any` |
| 功能概述 | 设置云台镜头变焦值。 |
| 参数 | `zoom`：变焦值。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.reset_initial`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.reset_initial` |
| 函数原型 | `GimbalWebRTCClient.reset_initial() -> Any` |
| 功能概述 | 重置云台初始位置。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.move_to_angle`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.move_to_angle` |
| 函数原型 | `GimbalWebRTCClient.move_to_angle(yaw: float, pitch: float, *, speed: int = 50, zoom: str | None = None) -> Any` |
| 功能概述 | 移动云台到指定角度。 |
| 参数 | `yaw`：云台水平角度或运动控制量。<br>`pitch`：云台俯仰角度或运动控制量。<br>`speed`：移动速度。 默认 `50`。<br>`zoom`：变焦值。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.pose`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.pose` |
| 函数原型 | `GimbalWebRTCClient.pose() -> Any` |
| 功能概述 | 获取云台当前姿态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.zoom`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.zoom` |
| 函数原型 | `GimbalWebRTCClient.zoom() -> Any` |
| 功能概述 | 获取云台当前变焦状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.cameras_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.cameras_status` |
| 函数原型 | `GimbalWebRTCClient.cameras_status() -> Any` |
| 功能概述 | 获取云台相机状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.snapshot`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.snapshot` |
| 函数原型 | `GimbalWebRTCClient.snapshot(stream: str = 'raw') -> bytes` |
| 功能概述 | 获取云台视频截图。 |
| 参数 | `stream`：视频流类型：raw 表示可见光，ir 表示红外。 默认 `'raw'`。 |
| 返回值 | 返回二进制数据。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.save_snapshot`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.save_snapshot` |
| 函数原型 | `GimbalWebRTCClient.save_snapshot(target: str | os.PathLike[str], *, stream: str = 'raw') -> str` |
| 功能概述 | 获取云台视频截图并保存到本地。 |
| 参数 | `target`：本地保存路径。<br>`stream`：视频流类型：raw 表示可见光，ir 表示红外。 默认 `'raw'`。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.recording_start`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.recording_start` |
| 函数原型 | `GimbalWebRTCClient.recording_start(stream: str, output_path: str) -> Any` |
| 功能概述 | 开始云台指定视频流录像。 |
| 参数 | `stream`：视频流类型：raw 表示可见光，ir 表示红外。<br>`output_path`：录像输出路径。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.recording_stop`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.recording_stop` |
| 函数原型 | `GimbalWebRTCClient.recording_stop(stream: str) -> Any` |
| 功能概述 | 停止云台指定视频流录像。 |
| 参数 | `stream`：视频流类型：raw 表示可见光，ir 表示红外。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.recording_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.recording_status` |
| 函数原型 | `GimbalWebRTCClient.recording_status() -> Any` |
| 功能概述 | 获取云台录像状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |

### `GimbalWebRTCClient.export_recent`

| 项目 | 内容 |
|---|---|
| 函数名 | `GimbalWebRTCClient.export_recent` |
| 函数原型 | `GimbalWebRTCClient.export_recent(stream: str, output_path: str, duration_ms: int) -> Any` |
| 功能概述 | 导出云台最近一段录像。 |
| 参数 | `stream`：视频流类型：raw 表示可见光，ir 表示红外。<br>`output_path`：录像输出路径。<br>`duration_ms`：导出时长，单位毫秒。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要机器人端云台驱动正在运行。 |
