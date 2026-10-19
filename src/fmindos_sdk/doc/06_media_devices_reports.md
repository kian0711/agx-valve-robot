# 06 媒体、外设与报告

### `NavClient.bgm_list`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.bgm_list` |
| 函数原型 | `NavClient.bgm_list() -> Any` |
| 功能概述 | 获取背景音乐列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.bgm_upload`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.bgm_upload` |
| 函数原型 | `NavClient.bgm_upload(filename: str | os.PathLike[str]) -> Any` |
| 功能概述 | 上传背景音乐文件。 |
| 参数 | `filename`：文件名或本地文件路径。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.bgm_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.bgm_delete` |
| 函数原型 | `NavClient.bgm_delete(name: str) -> Any` |
| 功能概述 | 删除背景音乐。 |
| 参数 | `name`：名称。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.bgm_play`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.bgm_play` |
| 函数原型 | `NavClient.bgm_play(name: str, **data: Any) -> Any` |
| 功能概述 | 播放背景音乐。 |
| 参数 | `name`：名称。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.bgm_stop`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.bgm_stop` |
| 函数原型 | `NavClient.bgm_stop() -> Any` |
| 功能概述 | 停止背景音乐播放。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.bgm_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.bgm_status` |
| 函数原型 | `NavClient.bgm_status() -> Any` |
| 功能概述 | 获取背景音乐播放状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_volume`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_volume` |
| 函数原型 | `NavClient.audio_volume() -> Any` |
| 功能概述 | 获取音频音量状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_volume_set`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_volume_set` |
| 函数原型 | `NavClient.audio_volume_set(volume: int | float, muted: bool | None = None) -> Any` |
| 功能概述 | 设置音频音量和静音状态。 |
| 参数 | `volume`：音量值。<br>`muted`：是否静音。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_status` |
| 函数原型 | `NavClient.audio_status() -> Any` |
| 功能概述 | 获取音频系统状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_state`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_state` |
| 函数原型 | `NavClient.audio_state() -> Any` |
| 功能概述 | 获取音频播放状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_tasks`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_tasks` |
| 函数原型 | `NavClient.audio_tasks() -> Any` |
| 功能概述 | 获取音频任务列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_task_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_task_create` |
| 函数原型 | `NavClient.audio_task_create(**data: Any) -> Any` |
| 功能概述 | 创建音频任务。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_task_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_task_get` |
| 函数原型 | `NavClient.audio_task_get(task_id: int) -> Any` |
| 功能概述 | 获取指定音频任务详情。 |
| 参数 | `task_id`：任务 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_task_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_task_update` |
| 函数原型 | `NavClient.audio_task_update(task_id: int, **data: Any) -> Any` |
| 功能概述 | 更新指定音频任务。 |
| 参数 | `task_id`：任务 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_task_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_task_delete` |
| 函数原型 | `NavClient.audio_task_delete(task_id: int) -> Any` |
| 功能概述 | 删除指定音频任务。 |
| 参数 | `task_id`：任务 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_task_program`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_task_program` |
| 函数原型 | `NavClient.audio_task_program(task_id: int, program: Any) -> Any` |
| 功能概述 | 设置指定音频任务的程序内容。 |
| 参数 | `task_id`：任务 ID。<br>`program`：程序内容。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_task_trigger`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_task_trigger` |
| 函数原型 | `NavClient.audio_task_trigger(key: str, text: str = '') -> Any` |
| 功能概述 | 触发指定音频任务。 |
| 参数 | `key`：任务 key。<br>`text`：文本内容。 默认 `''`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_task_run_stream`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_task_run_stream` |
| 函数原型 | `NavClient.audio_task_run_stream(key: str, text: str = '') -> Iterator[dict[str, Any] | str]` |
| 功能概述 | 运行音频任务并持续读取输出事件。 |
| 参数 | `key`：任务 key。<br>`text`：文本内容。 默认 `''`。 |
| 返回值 | 返回可迭代对象，可逐条读取数据。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.audio_task_run_stream_cancel`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.audio_task_run_stream_cancel` |
| 函数原型 | `NavClient.audio_task_run_stream_cancel() -> Any` |
| 功能概述 | 取消正在流式运行的音频任务。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tts_synthesize`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tts_synthesize` |
| 函数原型 | `NavClient.tts_synthesize(text: str, filename: str | None = None) -> Any` |
| 功能概述 | 把文本合成为语音文件。 |
| 参数 | `text`：文本内容。<br>`filename`：文件名或本地文件路径。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.tts_play`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.tts_play` |
| 函数原型 | `NavClient.tts_play(text: str, **extra: Any) -> Any` |
| 功能概述 | 直接播放文本语音。 |
| 参数 | `text`：文本内容。<br>`**extra`：附加业务字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.light_list`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.light_list` |
| 函数原型 | `NavClient.light_list() -> Any` |
| 功能概述 | 获取灯光设备列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.light_state`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.light_state` |
| 函数原型 | `NavClient.light_state() -> Any` |
| 功能概述 | 获取灯光状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.light_set`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.light_set` |
| 函数原型 | `NavClient.light_set(**data: Any) -> Any` |
| 功能概述 | 设置灯光状态。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.h1_motions`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.h1_motions` |
| 函数原型 | `NavClient.h1_motions() -> Any` |
| 功能概述 | 获取 H1 动作列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.h1_play`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.h1_play` |
| 函数原型 | `NavClient.h1_play(filename: str) -> Any` |
| 功能概述 | 播放指定 H1 动作文件。 |
| 参数 | `filename`：H1 动作文件名。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.reports`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.reports` |
| 函数原型 | `NavClient.reports() -> Any` |
| 功能概述 | 获取报告列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.report_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.report_delete` |
| 函数原型 | `NavClient.report_delete(report_id: str) -> Any` |
| 功能概述 | 删除指定报告。 |
| 参数 | `report_id`：报告 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.report_view`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.report_view` |
| 函数原型 | `NavClient.report_view(report_id: str) -> bytes` |
| 功能概述 | 获取指定报告的查看内容。 |
| 参数 | `report_id`：报告 ID。 |
| 返回值 | 返回二进制数据。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.report_file`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.report_file` |
| 函数原型 | `NavClient.report_file(report_id: str, filename: str, target: str | os.PathLike[str] | None = None) -> bytes | str` |
| 功能概述 | 获取或保存报告中的文件。 |
| 参数 | `report_id`：报告 ID。<br>`filename`：报告内文件名。<br>`target`：本地保存路径。 默认 `None`。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.report_detail_visibility`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.report_detail_visibility` |
| 函数原型 | `NavClient.report_detail_visibility(visible: bool) -> Any` |
| 功能概述 | 设置报告详情是否可见。 |
| 参数 | `visible`：是否可见。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.report_pdf`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.report_pdf` |
| 函数原型 | `NavClient.report_pdf(report_id: str, target: str | os.PathLike[str], *, engine: str | None = None) -> str` |
| 功能概述 | 导出指定报告为 PDF 文件。 |
| 参数 | `report_id`：报告 ID。<br>`target`：本地保存路径。<br>`engine`：导出引擎；不传使用默认值。 默认 `None`。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_recording_start`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_recording_start` |
| 函数原型 | `NavClient.video_recording_start(selection: str) -> Any` |
| 功能概述 | 开始视频录像。 |
| 参数 | `selection`：录像通道选择。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_recording_stop`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_recording_stop` |
| 函数原型 | `NavClient.video_recording_stop() -> Any` |
| 功能概述 | 停止视频录像。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_recording_status`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_recording_status` |
| 函数原型 | `NavClient.video_recording_status() -> Any` |
| 功能概述 | 获取视频录像状态。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_sessions`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_sessions` |
| 函数原型 | `NavClient.video_sessions() -> Any` |
| 功能概述 | 获取视频会话列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_session`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_session` |
| 函数原型 | `NavClient.video_session(session_id: str) -> Any` |
| 功能概述 | 获取指定视频会话详情。 |
| 参数 | `session_id`：视频会话 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_session_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_session_delete` |
| 函数原型 | `NavClient.video_session_delete(session_id: str) -> Any` |
| 功能概述 | 删除指定视频会话。 |
| 参数 | `session_id`：视频会话 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_asset_download`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_asset_download` |
| 函数原型 | `NavClient.video_asset_download(asset_id: str, target: str | os.PathLike[str]) -> str` |
| 功能概述 | 下载视频素材到本地文件。 |
| 参数 | `asset_id`：视频素材 ID。<br>`target`：本地保存路径。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_playback_offer`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_playback_offer` |
| 函数原型 | `NavClient.video_playback_offer(**data: Any) -> Any` |
| 功能概述 | 创建视频回放连接。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_playback_control`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_playback_control` |
| 函数原型 | `NavClient.video_playback_control(**data: Any) -> Any` |
| 功能概述 | 控制视频回放。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.video_playback_state`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.video_playback_state` |
| 函数原型 | `NavClient.video_playback_state(playback_id: str | None = None) -> Any` |
| 功能概述 | 获取视频回放状态。 |
| 参数 | `playback_id`：视频回放 ID。 默认 `None`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.camera_stream`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.camera_stream` |
| 函数原型 | `NavClient.camera_stream() -> bytes` |
| 功能概述 | 获取相机视频流数据。 |
| 参数 | 无 |
| 返回值 | 返回可迭代对象，可逐条读取数据。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.camera_snapshot`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.camera_snapshot` |
| 函数原型 | `NavClient.camera_snapshot() -> bytes` |
| 功能概述 | 获取相机截图。 |
| 参数 | 无 |
| 返回值 | 返回二进制数据。 |
| 备注 | 需要先登录；登录后自动鉴权。 |
