# 05 程序资源、模板与巡检

### `NavClient.kb`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.kb` |
| 函数原型 | `NavClient.kb() -> Any` |
| 功能概述 | 获取知识库列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.kb_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.kb_create` |
| 函数原型 | `NavClient.kb_create(**data: Any) -> Any` |
| 功能概述 | 创建知识库条目。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.kb_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.kb_get` |
| 函数原型 | `NavClient.kb_get(kb_id: int) -> Any` |
| 功能概述 | 获取指定知识库条目。 |
| 参数 | `kb_id`：知识库条目 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.kb_update`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.kb_update` |
| 函数原型 | `NavClient.kb_update(kb_id: int, **data: Any) -> Any` |
| 功能概述 | 更新指定知识库条目。 |
| 参数 | `kb_id`：知识库条目 ID。<br>`**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.kb_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.kb_delete` |
| 函数原型 | `NavClient.kb_delete(kb_id: int) -> Any` |
| 功能概述 | 删除指定知识库条目。 |
| 参数 | `kb_id`：知识库条目 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.templates`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.templates` |
| 函数原型 | `NavClient.templates() -> Any` |
| 功能概述 | 获取模板列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.template_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.template_create` |
| 函数原型 | `NavClient.template_create(**data: Any) -> Any` |
| 功能概述 | 创建模板。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.template_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.template_get` |
| 函数原型 | `NavClient.template_get(template_id: int) -> Any` |
| 功能概述 | 获取指定模板详情。 |
| 参数 | `template_id`：模板 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.template_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.template_delete` |
| 函数原型 | `NavClient.template_delete(template_id: int) -> Any` |
| 功能概述 | 删除指定模板。 |
| 参数 | `template_id`：模板 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.template_program`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.template_program` |
| 函数原型 | `NavClient.template_program(template_id: int, program: Any) -> Any` |
| 功能概述 | 设置指定模板的程序内容。 |
| 参数 | `template_id`：模板 ID。<br>`program`：程序内容。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.template_generate`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.template_generate` |
| 函数原型 | `NavClient.template_generate(template_id: int, task_name: str, task_description: str = '') -> Any` |
| 功能概述 | 根据模板生成任务。 |
| 参数 | `template_id`：模板 ID。<br>`task_name`：生成任务的名称。<br>`task_description`：生成任务的描述。 默认 `''`。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.functions`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.functions` |
| 函数原型 | `NavClient.functions() -> Any` |
| 功能概述 | 获取功能列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.function_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.function_create` |
| 函数原型 | `NavClient.function_create(**data: Any) -> Any` |
| 功能概述 | 创建功能。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.function_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.function_get` |
| 函数原型 | `NavClient.function_get(function_id: int) -> Any` |
| 功能概述 | 获取指定功能详情。 |
| 参数 | `function_id`：功能 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.function_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.function_delete` |
| 函数原型 | `NavClient.function_delete(function_id: int) -> Any` |
| 功能概述 | 删除指定功能。 |
| 参数 | `function_id`：功能 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.function_program`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.function_program` |
| 函数原型 | `NavClient.function_program(function_id: int, program: Any) -> Any` |
| 功能概述 | 设置指定功能的程序内容。 |
| 参数 | `function_id`：功能 ID。<br>`program`：程序内容。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.inspection_points`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.inspection_points` |
| 函数原型 | `NavClient.inspection_points() -> Any` |
| 功能概述 | 获取巡检点列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.inspection_point_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.inspection_point_create` |
| 函数原型 | `NavClient.inspection_point_create(**data: Any) -> Any` |
| 功能概述 | 创建巡检点。 |
| 参数 | `**data`：业务数据字段。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.inspection_point_get`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.inspection_point_get` |
| 函数原型 | `NavClient.inspection_point_get(function_id: int) -> Any` |
| 功能概述 | 获取指定巡检点详情。 |
| 参数 | `function_id`：巡检点 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.inspection_point_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.inspection_point_delete` |
| 函数原型 | `NavClient.inspection_point_delete(function_id: int) -> Any` |
| 功能概述 | 删除指定巡检点。 |
| 参数 | `function_id`：巡检点 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.inspection_point_program`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.inspection_point_program` |
| 函数原型 | `NavClient.inspection_point_program(function_id: int, program: Any) -> Any` |
| 功能概述 | 设置指定巡检点的程序内容。 |
| 参数 | `function_id`：巡检点 ID。<br>`program`：程序内容。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |
