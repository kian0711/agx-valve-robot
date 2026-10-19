# nav-sdk 函数参考

本文档面向 SDK 使用者，只说明函数用途、参数、返回值和注意事项。

使用约定：

- 用户先创建 `NavClient()`，再调用 `login(username, password)` 登录。
- 登录成功后，同一个客户端后续函数会自动鉴权，不需要用户手动传鉴权信息。
- 构造函数不传地址时使用 SDK 默认目标；需要连接其他机器人时再传 `base_url` 或 `host`。
- 文档按功能拆分，函数原型保持 Python 调用方式。

## 文档目录

| 文件 | 内容 |
|---|---|
| `01_client_auth.md` | 客户端创建、登录、用户管理 |
| `02_topics.md` | ROS 2 话题订阅、读取、回调转发 |
| `03_maps_waypoints_zones.md` | 地图、点位、回充点、录制路线、区域 |
| `04_navigation_tasks.md` | 导航、任务、定时计划、任务报告和告警 |
| `05_program_resources.md` | 知识库、模板、功能、巡检点 |
| `06_media_devices_reports.md` | 音频、灯光、H1、报告、视频、相机 |
| `07_status_settings_network.md` | 事件、状态、设置、品牌、Wi-Fi |
| `08_network_bridge.md` | 本机话题转发配置和启动 |
| `09_driver_video.md` | USB 摄像头、云台视频和云台控制 |
