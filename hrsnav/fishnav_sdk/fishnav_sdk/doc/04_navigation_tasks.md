# 04 导航与任务

### `NavClient.nav_start`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_start` |
| 函数原型 | `NavClient.nav_start(map_id: int, waypoint_ids: list[int] | None = None, **extra: Any) -> Any` |
| 功能概述 | 在指定地图上启动导航。 |
| 参数 | `map_id`：地图 ID。<br>`waypoint_ids`：点位 ID 列表。 默认 `None`。<br>`**extra`：附加业务字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_stop`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_stop` |
| 函数原型 | `NavClient.nav_stop() -> Any` |
| 功能概述 | 停止当前导航。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_goto_waypoint`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_goto_waypoint` |
| 函数原型 | `NavClient.nav_goto_waypoint(waypoint_id: int, **extra: Any) -> Any` |
| 功能概述 | 导航到指定点位。 |
| 参数 | `waypoint_id`：点位 ID。<br>`**extra`：附加业务字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_goto_point`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_goto_point` |
| 函数原型 | `NavClient.nav_goto_point(**point: Any) -> Any` |
| 功能概述 | 导航到指定坐标点。 |
| 参数 | `**point`：目标点坐标和姿态字段，例如 x、y、yaw。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_dock_to_waypoint`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_dock_to_waypoint` |
| 函数原型 | `NavClient.nav_dock_to_waypoint(waypoint_id: int, **extra: Any) -> Any` |
| 功能概述 | 导航到指定回充点位。 |
| 参数 | `waypoint_id`：点位 ID。<br>`**extra`：附加业务字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_stop_goto_waypoint`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_stop_goto_waypoint` |
| 函数原型 | `NavClient.nav_stop_goto_waypoint() -> Any` |
| 功能概述 | 停止前往点位任务。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_pause_goto_waypoint`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_pause_goto_waypoint` |
| 函数原型 | `NavClient.nav_pause_goto_waypoint() -> Any` |
| 功能概述 | 暂停前往点位任务。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_resume_goto_waypoint`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_resume_goto_waypoint` |
| 函数原型 | `NavClient.nav_resume_goto_waypoint() -> Any` |
| 功能概述 | 恢复前往点位任务。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_current_position`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_current_position` |
| 函数原型 | `NavClient.nav_current_position() -> Any` |
| 功能概述 | 获取机器人当前导航位置。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_state`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_state` |
| 函数原型 | `NavClient.nav_state() -> Any` |
| 功能概述 | 获取当前导航状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_estop_state`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_estop_state` |
| 函数原型 | `NavClient.nav_estop_state() -> Any` |
| 功能概述 | 获取导航急停状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_follow_recorded_route`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_follow_recorded_route` |
| 函数原型 | `NavClient.nav_follow_recorded_route(route_id: int, **extra: Any) -> Any` |
| 功能概述 | 按录制路线执行跟随导航。 |
| 参数 | `route_id`：录制路线 ID。<br>`**extra`：附加业务字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.nav_set_start_point`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.nav_set_start_point` |
| 函数原型 | `NavClient.nav_set_start_point(map_id: int, **pose: Any) -> Any` |
| 功能概述 | 设置指定地图中的导航起点。 |
| 参数 | `map_id`：地图 ID。<br>`**pose`：起始点坐标和姿态字段，例如 x、y、yaw。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks` |
| 函数原型 | `NavClient.tasks(map_id: int | None = None) -> Any` |
| 功能概述 | 获取任务列表。 |
| 参数 | `map_id`：地图 ID。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_create` |
| 函数原型 | `NavClient.task_create(name: str, description: str = '') -> Any` |
| 功能概述 | 创建任务。 |
| 参数 | `name`：名称。<br>`description`：描述信息。 默认 `''`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_get` |
| 函数原型 | `NavClient.task_get(task_id: int) -> Any` |
| 功能概述 | 获取指定任务详情。 |
| 参数 | `task_id`：任务 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_update` |
| 函数原型 | `NavClient.task_update(task_id: int, **data: Any) -> Any` |
| 功能概述 | 更新指定任务信息。 |
| 参数 | `task_id`：任务 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_delete` |
| 函数原型 | `NavClient.task_delete(task_id: int) -> Any` |
| 功能概述 | 删除指定任务。 |
| 参数 | `task_id`：任务 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_program`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_program` |
| 函数原型 | `NavClient.task_program(task_id: int, program: Any) -> Any` |
| 功能概述 | 设置指定任务的程序内容。 |
| 参数 | `task_id`：任务 ID。<br>`program`：程序内容。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_export`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_export` |
| 函数原型 | `NavClient.task_export(task_id: int, target: str | os.PathLike[str]) -> str` |
| 功能概述 | 导出指定任务到本地文件。 |
| 参数 | `task_id`：任务 ID。<br>`target`：本地保存路径。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_import`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_import` |
| 函数原型 | `NavClient.task_import(filename: str | os.PathLike[str]) -> Any` |
| 功能概述 | 从本地文件导入任务。 |
| 参数 | `filename`：文件名或本地文件路径。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_run`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_run` |
| 函数原型 | `NavClient.task_run(task_id: int, **data: Any) -> Any` |
| 功能概述 | 运行指定任务。 |
| 参数 | `task_id`：任务 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_cancel`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_cancel` |
| 函数原型 | `NavClient.task_cancel(task_id: int) -> Any` |
| 功能概述 | 取消指定任务。 |
| 参数 | `task_id`：任务 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks_cancel_all`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks_cancel_all` |
| 函数原型 | `NavClient.tasks_cancel_all() -> Any` |
| 功能概述 | 取消所有正在运行或等待的任务。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks_current_run`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks_current_run` |
| 函数原型 | `NavClient.tasks_current_run() -> Any` |
| 功能概述 | 获取当前正在运行的任务。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks_run_report_current`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks_run_report_current` |
| 函数原型 | `NavClient.tasks_run_report_current() -> Any` |
| 功能概述 | 获取当前任务运行报告。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks_run_report_stream`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks_run_report_stream` |
| 函数原型 | `NavClient.tasks_run_report_stream() -> Iterator[dict[str, Any] | str]` |
| 功能概述 | 持续读取任务运行报告事件。 |
| 参数 | 无 |
| 返回值 | 返回可迭代对象，可逐条读取数据。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks_run_report_media`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks_run_report_media` |
| 函数原型 | `NavClient.tasks_run_report_media(run_id: int | str, filename: str, target: str | os.PathLike[str]) -> str` |
| 功能概述 | 下载任务运行报告中的媒体文件。 |
| 参数 | `run_id`：任务运行 ID。<br>`filename`：文件名或本地文件路径。<br>`target`：本地保存路径。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks_alert_current`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks_alert_current` |
| 函数原型 | `NavClient.tasks_alert_current(*, include_media: bool | int | None = None) -> Any` |
| 功能概述 | 获取当前任务告警。 |
| 参数 | `include_media`：是否包含媒体信息。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks_alert_continue`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks_alert_continue` |
| 函数原型 | `NavClient.tasks_alert_continue(**data: Any) -> Any` |
| 功能概述 | 处理当前告警并继续任务。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tasks_alert_keep_paused`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tasks_alert_keep_paused` |
| 函数原型 | `NavClient.tasks_alert_keep_paused(**data: Any) -> Any` |
| 功能概述 | 处理当前告警并保持任务暂停。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedules`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedules` |
| 函数原型 | `NavClient.task_schedules() -> Any` |
| 功能概述 | 获取任务定时计划列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_create` |
| 函数原型 | `NavClient.task_schedule_create(task_id: int, time_of_day: str, *, schedule_group_id: int | None = None, schedule_type: str = 'daily', start_date: str | None = None, enabled: bool = True, name: str | None = None, remark: str | None = None) -> Any` |
| 功能概述 | 创建任务定时计划。 |
| 参数 | `task_id`：任务 ID。<br>`time_of_day`：执行时间，通常为 HH:MM 或 HH:MM:SS。<br>`schedule_group_id`：定时计划分组 ID。 默认 `None`。<br>`schedule_type`：定时类型，例如 daily。 默认 `'daily'`。<br>`start_date`：开始日期。 默认 `None`。<br>`enabled`：是否启用。 默认 `True`。<br>`name`：名称。 默认 `None`。<br>`remark`：备注。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_update` |
| 函数原型 | `NavClient.task_schedule_update(schedule_id: int, **data: Any) -> Any` |
| 功能概述 | 更新任务定时计划。 |
| 参数 | `schedule_id`：定时计划 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_delete` |
| 函数原型 | `NavClient.task_schedule_delete(schedule_id: int) -> Any` |
| 功能概述 | 删除任务定时计划。 |
| 参数 | `schedule_id`：定时计划 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_run_now`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_run_now` |
| 函数原型 | `NavClient.task_schedule_run_now(schedule_id: int) -> Any` |
| 功能概述 | 立即运行指定任务定时计划。 |
| 参数 | `schedule_id`：定时计划 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_groups`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_groups` |
| 函数原型 | `NavClient.task_schedule_groups() -> Any` |
| 功能概述 | 获取任务定时计划分组列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_group_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_group_create` |
| 函数原型 | `NavClient.task_schedule_group_create(name: str, *, enabled: bool = True, is_current: bool = False, remark: str | None = None) -> Any` |
| 功能概述 | 创建任务定时计划分组。 |
| 参数 | `name`：名称。<br>`enabled`：是否启用。 默认 `True`。<br>`is_current`：是否设为当前分组。 默认 `False`。<br>`remark`：备注。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_group_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_group_update` |
| 函数原型 | `NavClient.task_schedule_group_update(group_id: int, **data: Any) -> Any` |
| 功能概述 | 更新任务定时计划分组。 |
| 参数 | `group_id`：分组 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_group_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_group_delete` |
| 函数原型 | `NavClient.task_schedule_group_delete(group_id: int) -> Any` |
| 功能概述 | 删除任务定时计划分组。 |
| 参数 | `group_id`：分组 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.task_schedule_group_run_now`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.task_schedule_group_run_now` |
| 函数原型 | `NavClient.task_schedule_group_run_now(group_id: int) -> Any` |
| 功能概述 | 立即运行指定定时计划分组。 |
| 参数 | `group_id`：分组 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |
