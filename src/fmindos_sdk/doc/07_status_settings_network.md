# 07 状态、设置与网络

### `NavClient.events_poll`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.events_poll` |
| 函数原型 | `NavClient.events_poll(timeout: float = 5, since: float | None = None) -> Any` |
| 功能概述 | 轮询系统事件。 |
| 参数 | `timeout`：超时时间，单位秒；不传则使用默认值。 默认 `5`。<br>`since`：起始时间戳。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.events_history`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.events_history` |
| 函数原型 | `NavClient.events_history(limit: int = 20, since: float | None = None) -> Any` |
| 功能概述 | 获取历史事件列表。 |
| 参数 | `limit`：返回数量上限。 默认 `20`。<br>`since`：起始时间戳。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.events_state`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.events_state` |
| 函数原型 | `NavClient.events_state() -> Any` |
| 功能概述 | 获取事件系统状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.events_wait_arrival`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.events_wait_arrival` |
| 函数原型 | `NavClient.events_wait_arrival(waypoint_id: int, timeout: float = 120) -> Any` |
| 功能概述 | 等待机器人到达指定点位。 |
| 参数 | `waypoint_id`：点位 ID。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `120`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.events_wait_nav_started`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.events_wait_nav_started` |
| 函数原型 | `NavClient.events_wait_nav_started(timeout: float = 60) -> Any` |
| 功能概述 | 等待导航开始。 |
| 参数 | `timeout`：超时时间，单位秒；不传则使用默认值。 默认 `60`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.events_wait_dock_complete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.events_wait_dock_complete` |
| 函数原型 | `NavClient.events_wait_dock_complete(timeout: float = 300) -> Any` |
| 功能概述 | 等待回充任务完成。 |
| 参数 | `timeout`：超时时间，单位秒；不传则使用默认值。 默认 `300`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.status`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.status` |
| 函数原型 | `NavClient.status() -> Any` |
| 功能概述 | 获取机器人总体状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.status_health`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.status_health` |
| 函数原型 | `NavClient.status_health() -> Any` |
| 功能概述 | 获取机器人健康状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.status_current_pose`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.status_current_pose` |
| 函数原型 | `NavClient.status_current_pose() -> Any` |
| 功能概述 | 获取机器人当前位姿。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.status_arrived`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.status_arrived` |
| 函数原型 | `NavClient.status_arrived(target_id: int) -> Any` |
| 功能概述 | 判断机器人是否到达指定目标。 |
| 参数 | `target_id`：目标 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.status_nav_serial`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.status_nav_serial` |
| 函数原型 | `NavClient.status_nav_serial() -> Any` |
| 功能概述 | 获取导航串口状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.battery_low_threshold`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.battery_low_threshold` |
| 函数原型 | `NavClient.battery_low_threshold() -> Any` |
| 功能概述 | 获取低电量阈值。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.battery_low_threshold_set`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.battery_low_threshold_set` |
| 函数原型 | `NavClient.battery_low_threshold_set(threshold: int | float) -> Any` |
| 功能概述 | 设置低电量阈值。 |
| 参数 | `threshold`：阈值。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.core_settings`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.core_settings` |
| 函数原型 | `NavClient.core_settings() -> Any` |
| 功能概述 | 获取核心设置列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.core_setting_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.core_setting_get` |
| 函数原型 | `NavClient.core_setting_get(name: str) -> Any` |
| 功能概述 | 获取指定核心设置。 |
| 参数 | `name`：名称。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.core_setting_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.core_setting_update` |
| 函数原型 | `NavClient.core_setting_update(name: str, value: Any) -> Any` |
| 功能概述 | 更新指定核心设置。 |
| 参数 | `name`：名称。<br>`value`：设置值。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.settings`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.settings` |
| 函数原型 | `NavClient.settings() -> Any` |
| 功能概述 | 获取普通设置列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.setting_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.setting_get` |
| 函数原型 | `NavClient.setting_get(name: str) -> Any` |
| 功能概述 | 获取指定普通设置。 |
| 参数 | `name`：名称。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.setting_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.setting_create` |
| 函数原型 | `NavClient.setting_create(name: str, value: Any, **extra: Any) -> Any` |
| 功能概述 | 创建普通设置。 |
| 参数 | `name`：名称。<br>`value`：设置值。<br>`**extra`：附加业务字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.setting_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.setting_update` |
| 函数原型 | `NavClient.setting_update(name: str, value: Any) -> Any` |
| 功能概述 | 更新普通设置。 |
| 参数 | `name`：名称。<br>`value`：设置值。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.setting_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.setting_delete` |
| 函数原型 | `NavClient.setting_delete(name: str) -> Any` |
| 功能概述 | 删除普通设置。 |
| 参数 | `name`：名称。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.device_id`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.device_id` |
| 函数原型 | `NavClient.device_id() -> Any` |
| 功能概述 | 获取设备 ID。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.system_info`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.system_info` |
| 函数原型 | `NavClient.system_info() -> Any` |
| 功能概述 | 获取系统信息。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.branding`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.branding` |
| 函数原型 | `NavClient.branding() -> Any` |
| 功能概述 | 获取品牌配置。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.branding_logo`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.branding_logo` |
| 函数原型 | `NavClient.branding_logo(version: str | None = None) -> bytes` |
| 功能概述 | 获取品牌 Logo 文件。 |
| 参数 | `version`：版本号；不传则获取当前版本。 默认 `None`。 |
| 返回值 | 返回二进制数据。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.admin_branding_title`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.admin_branding_title` |
| 函数原型 | `NavClient.admin_branding_title(title: str, **extra: Any) -> Any` |
| 功能概述 | 设置品牌标题。 |
| 参数 | `title`：标题。<br>`**extra`：附加业务字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.admin_branding_logo`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.admin_branding_logo` |
| 函数原型 | `NavClient.admin_branding_logo(filename: str | os.PathLike[str]) -> Any` |
| 功能概述 | 上传品牌 Logo。 |
| 参数 | `filename`：文件名或本地文件路径。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.admin_planner_config`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.admin_planner_config` |
| 函数原型 | `NavClient.admin_planner_config() -> Any` |
| 功能概述 | 获取规划器配置。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.admin_planner_config_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.admin_planner_config_update` |
| 函数原型 | `NavClient.admin_planner_config_update(content: str) -> Any` |
| 功能概述 | 更新规划器配置。 |
| 参数 | `content`：配置文本内容。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.wifi_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.wifi_status` |
| 函数原型 | `NavClient.wifi_status() -> Any` |
| 功能概述 | 获取 Wi-Fi 状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.wifi_scan`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.wifi_scan` |
| 函数原型 | `NavClient.wifi_scan() -> Any` |
| 功能概述 | 扫描可用 Wi-Fi。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.wifi_saved`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.wifi_saved` |
| 函数原型 | `NavClient.wifi_saved() -> Any` |
| 功能概述 | 获取已保存 Wi-Fi 列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.wifi_connect`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.wifi_connect` |
| 函数原型 | `NavClient.wifi_connect(ssid: str, password: str = '') -> Any` |
| 功能概述 | 连接指定 Wi-Fi。 |
| 参数 | `ssid`：Wi-Fi 名称。<br>`password`：密码。 默认 `''`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.wifi_disconnect`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.wifi_disconnect` |
| 函数原型 | `NavClient.wifi_disconnect() -> Any` |
| 功能概述 | 断开当前 Wi-Fi。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.wifi_saved_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.wifi_saved_delete` |
| 函数原型 | `NavClient.wifi_saved_delete(uuid_value: str) -> Any` |
| 功能概述 | 删除已保存 Wi-Fi 配置。 |
| 参数 | `uuid_value`：已保存 Wi-Fi 配置 UUID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |
