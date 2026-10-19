# 03 地图、点位与区域

### `NavClient.maps_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_create` |
| 函数原型 | `NavClient.maps_create(name: str, env_type: str | None = None, **extra: Any) -> Any` |
| 功能概述 | 创建新地图。 |
| 参数 | `name`：名称。<br>`env_type`：地图环境类型。 默认 `None`。<br>`**extra`：附加业务字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_create_cancel`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_create_cancel` |
| 函数原型 | `NavClient.maps_create_cancel(map_id: int | None = None) -> Any` |
| 功能概述 | 取消正在进行的建图。 |
| 参数 | `map_id`：地图 ID。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_create_finish`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_create_finish` |
| 函数原型 | `NavClient.maps_create_finish(map_id: int) -> Any` |
| 功能概述 | 完成建图并保存指定地图。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_continue_start`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_continue_start` |
| 函数原型 | `NavClient.maps_continue_start(map_id: int) -> Any` |
| 功能概述 | 基于已有地图继续建图。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_continue_save`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_continue_save` |
| 函数原型 | `NavClient.maps_continue_save(map_id: int) -> Any` |
| 功能概述 | 保存继续建图的结果。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_lidar_cover_calibrate`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_lidar_cover_calibrate` |
| 函数原型 | `NavClient.maps_lidar_cover_calibrate(**data: Any) -> Any` |
| 功能概述 | 执行雷达覆盖区域标定。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_list`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_list` |
| 函数原型 | `NavClient.maps_list(*, summary: bool | int | None = None, map_id: int | None = None) -> Any` |
| 功能概述 | 获取地图列表。 |
| 参数 | `summary`：是否只返回摘要信息。 默认 `None`。<br>`map_id`：地图 ID。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_get` |
| 函数原型 | `NavClient.maps_get(map_id: int) -> Any` |
| 功能概述 | 获取指定地图详情。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_update` |
| 函数原型 | `NavClient.maps_update(map_id: int, **data: Any) -> Any` |
| 功能概述 | 更新指定地图信息。 |
| 参数 | `map_id`：地图 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_delete` |
| 函数原型 | `NavClient.maps_delete(map_id: int) -> Any` |
| 功能概述 | 删除指定地图。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_2d_map`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_2d_map` |
| 函数原型 | `NavClient.maps_2d_map(map_id: int) -> bytes` |
| 功能概述 | 获取指定地图的 2D 地图文件。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回二进制数据。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_3d_map`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_3d_map` |
| 函数原型 | `NavClient.maps_3d_map(map_id: int) -> bytes` |
| 功能概述 | 获取指定地图的 3D 地图文件。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回二进制数据。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_show_3d`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_show_3d` |
| 函数原型 | `NavClient.maps_show_3d(map_id: int) -> Any` |
| 功能概述 | 开启或刷新指定地图的 3D 显示数据。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_show_3d_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_show_3d_get` |
| 函数原型 | `NavClient.maps_show_3d_get(map_id: int) -> Any` |
| 功能概述 | 获取指定地图的 3D 显示状态。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_relocalization_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_relocalization_status` |
| 函数原型 | `NavClient.maps_relocalization_status(map_id: int) -> Any` |
| 功能概述 | 获取指定地图的重定位状态。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_relocalization_rebuild`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_relocalization_rebuild` |
| 函数原型 | `NavClient.maps_relocalization_rebuild(map_id: int) -> Any` |
| 功能概述 | 重建指定地图的重定位数据。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_export`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_export` |
| 函数原型 | `NavClient.maps_export(map_id: int, target: str | os.PathLike[str]) -> str` |
| 功能概述 | 导出指定地图到本地文件。 |
| 参数 | `map_id`：地图 ID。<br>`target`：本地保存路径。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_import`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_import` |
| 函数原型 | `NavClient.maps_import(filename: str | os.PathLike[str]) -> Any` |
| 功能概述 | 从本地文件导入地图。 |
| 参数 | `filename`：文件名或本地文件路径。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_trash`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_trash` |
| 函数原型 | `NavClient.maps_trash() -> Any` |
| 功能概述 | 获取地图回收站列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_trash_restore`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_trash_restore` |
| 函数原型 | `NavClient.maps_trash_restore(trash_id: int) -> Any` |
| 功能概述 | 从回收站恢复地图。 |
| 参数 | `trash_id`：回收站条目 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.maps_trash_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.maps_trash_delete` |
| 函数原型 | `NavClient.maps_trash_delete(trash_id: int) -> Any` |
| 功能概述 | 从回收站永久删除地图。 |
| 参数 | `trash_id`：回收站条目 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.waypoints`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.waypoints` |
| 函数原型 | `NavClient.waypoints(map_id: int, *, summary: bool | int | None = None) -> Any` |
| 功能概述 | 获取指定地图的点位列表。 |
| 参数 | `map_id`：地图 ID。<br>`summary`：是否只返回摘要信息。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.waypoint_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.waypoint_create` |
| 函数原型 | `NavClient.waypoint_create(map_id: int, **data: Any) -> Any` |
| 功能概述 | 在指定地图中创建点位。 |
| 参数 | `map_id`：地图 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.waypoint_current_position`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.waypoint_current_position` |
| 函数原型 | `NavClient.waypoint_current_position(map_id: int, **data: Any) -> Any` |
| 功能概述 | 把机器人当前位置保存为地图点位。 |
| 参数 | `map_id`：地图 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.waypoint_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.waypoint_get` |
| 函数原型 | `NavClient.waypoint_get(map_id: int, waypoint_id: int) -> Any` |
| 功能概述 | 获取指定点位详情。 |
| 参数 | `map_id`：地图 ID。<br>`waypoint_id`：点位 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.waypoint_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.waypoint_update` |
| 函数原型 | `NavClient.waypoint_update(map_id: int, waypoint_id: int, **data: Any) -> Any` |
| 功能概述 | 更新指定点位信息。 |
| 参数 | `map_id`：地图 ID。<br>`waypoint_id`：点位 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.waypoint_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.waypoint_delete` |
| 函数原型 | `NavClient.waypoint_delete(map_id: int, waypoint_id: int) -> Any` |
| 功能概述 | 删除指定点位。 |
| 参数 | `map_id`：地图 ID。<br>`waypoint_id`：点位 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.waypoints_clear`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.waypoints_clear` |
| 函数原型 | `NavClient.waypoints_clear(map_id: int) -> Any` |
| 功能概述 | 清空指定地图中的点位。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.waypoints_copy_from`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.waypoints_copy_from` |
| 函数原型 | `NavClient.waypoints_copy_from(map_id: int, from_map_id: int) -> Any` |
| 功能概述 | 从另一个地图复制点位到当前地图。 |
| 参数 | `map_id`：地图 ID。<br>`from_map_id`：来源地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.dock_waypoint`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.dock_waypoint` |
| 函数原型 | `NavClient.dock_waypoint(map_id: int) -> Any` |
| 功能概述 | 获取指定地图的回充点位。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.dock_waypoint_set`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.dock_waypoint_set` |
| 函数原型 | `NavClient.dock_waypoint_set(map_id: int, waypoint_id: int) -> Any` |
| 功能概述 | 设置指定地图的回充点位。 |
| 参数 | `map_id`：地图 ID。<br>`waypoint_id`：点位 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.dock_waypoint_clear`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.dock_waypoint_clear` |
| 函数原型 | `NavClient.dock_waypoint_clear(map_id: int) -> Any` |
| 功能概述 | 清除指定地图的回充点位设置。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.recorded_route_recording_start`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.recorded_route_recording_start` |
| 函数原型 | `NavClient.recorded_route_recording_start(map_id: int) -> Any` |
| 功能概述 | 开始在指定地图中录制路线。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.recorded_route_recording_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.recorded_route_recording_status` |
| 函数原型 | `NavClient.recorded_route_recording_status(map_id: int) -> Any` |
| 功能概述 | 获取路线录制状态。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.recorded_route_recording_cancel`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.recorded_route_recording_cancel` |
| 函数原型 | `NavClient.recorded_route_recording_cancel(map_id: int) -> Any` |
| 功能概述 | 取消当前路线录制。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.recorded_route_recording_save`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.recorded_route_recording_save` |
| 函数原型 | `NavClient.recorded_route_recording_save(map_id: int, **data: Any) -> Any` |
| 功能概述 | 保存当前录制路线。 |
| 参数 | `map_id`：地图 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.recorded_routes`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.recorded_routes` |
| 函数原型 | `NavClient.recorded_routes(map_id: int) -> Any` |
| 功能概述 | 获取指定地图的录制路线列表。 |
| 参数 | `map_id`：地图 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.recorded_route_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.recorded_route_get` |
| 函数原型 | `NavClient.recorded_route_get(map_id: int, route_id: int) -> Any` |
| 功能概述 | 获取指定录制路线详情。 |
| 参数 | `map_id`：地图 ID。<br>`route_id`：录制路线 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.recorded_route_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.recorded_route_update` |
| 函数原型 | `NavClient.recorded_route_update(map_id: int, route_id: int, **data: Any) -> Any` |
| 功能概述 | 更新指定录制路线信息。 |
| 参数 | `map_id`：地图 ID。<br>`route_id`：录制路线 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.recorded_route_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.recorded_route_delete` |
| 函数原型 | `NavClient.recorded_route_delete(map_id: int, route_id: int) -> Any` |
| 功能概述 | 删除指定录制路线。 |
| 参数 | `map_id`：地图 ID。<br>`route_id`：录制路线 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.forbidden_zones`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.forbidden_zones` |
| 函数原型 | `NavClient.forbidden_zones(map_id: int, **query: Any) -> Any` |
| 功能概述 | 获取指定地图的禁行区列表。 |
| 参数 | `map_id`：地图 ID。<br>`**query`：查询条件字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.forbidden_zone_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.forbidden_zone_create` |
| 函数原型 | `NavClient.forbidden_zone_create(map_id: int, **data: Any) -> Any` |
| 功能概述 | 创建禁行区。 |
| 参数 | `map_id`：地图 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.forbidden_zone_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.forbidden_zone_update` |
| 函数原型 | `NavClient.forbidden_zone_update(map_id: int, zone_id: int, **data: Any) -> Any` |
| 功能概述 | 更新禁行区。 |
| 参数 | `map_id`：地图 ID。<br>`zone_id`：区域 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.forbidden_zone_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.forbidden_zone_delete` |
| 函数原型 | `NavClient.forbidden_zone_delete(map_id: int, zone_id: int) -> Any` |
| 功能概述 | 删除禁行区。 |
| 参数 | `map_id`：地图 ID。<br>`zone_id`：区域 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.slow_zones`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.slow_zones` |
| 函数原型 | `NavClient.slow_zones(map_id: int, **query: Any) -> Any` |
| 功能概述 | 获取指定地图的慢行区列表。 |
| 参数 | `map_id`：地图 ID。<br>`**query`：查询条件字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.slow_zone_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.slow_zone_create` |
| 函数原型 | `NavClient.slow_zone_create(map_id: int, **data: Any) -> Any` |
| 功能概述 | 创建慢行区。 |
| 参数 | `map_id`：地图 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.slow_zone_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.slow_zone_update` |
| 函数原型 | `NavClient.slow_zone_update(map_id: int, zone_id: int, **data: Any) -> Any` |
| 功能概述 | 更新慢行区。 |
| 参数 | `map_id`：地图 ID。<br>`zone_id`：区域 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.slow_zone_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.slow_zone_delete` |
| 函数原型 | `NavClient.slow_zone_delete(map_id: int, zone_id: int) -> Any` |
| 功能概述 | 删除慢行区。 |
| 参数 | `map_id`：地图 ID。<br>`zone_id`：区域 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.stop_zones`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.stop_zones` |
| 函数原型 | `NavClient.stop_zones(map_id: int, **query: Any) -> Any` |
| 功能概述 | 获取指定地图的停止区列表。 |
| 参数 | `map_id`：地图 ID。<br>`**query`：查询条件字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.stop_zone_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.stop_zone_create` |
| 函数原型 | `NavClient.stop_zone_create(map_id: int, **data: Any) -> Any` |
| 功能概述 | 创建停止区。 |
| 参数 | `map_id`：地图 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.stop_zone_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.stop_zone_update` |
| 函数原型 | `NavClient.stop_zone_update(map_id: int, zone_id: int, **data: Any) -> Any` |
| 功能概述 | 更新停止区。 |
| 参数 | `map_id`：地图 ID。<br>`zone_id`：区域 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.stop_zone_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.stop_zone_delete` |
| 函数原型 | `NavClient.stop_zone_delete(map_id: int, zone_id: int) -> Any` |
| 功能概述 | 删除停止区。 |
| 参数 | `map_id`：地图 ID。<br>`zone_id`：区域 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |
