# 任务接口

## 基础地址

- `http://<host>:8888/api/nav`


## 说明

- 任务接口默认需要 `Authorization: Bearer <token>`
- 任务导入导出涉及文件下载或上传，格式见各接口说明

## `[GET] /api/nav/tasks`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

- 无

#### Query

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 否 | integer | - | 按地图 ID 过滤任务 |

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "获取任务列表成功",
  "data": []
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/tasks?map_id=1" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/tasks`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 是 | string | - | 任务名称 |
| `description` | 否 | string | `""` | 任务描述 |

### 请求示例

```json
{
  "name": "巡检任务",
  "description": "每日巡检"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "创建任务成功",
  "data": {
    "id": 1
  }
}
```

### 错误响应

- HTTP `400`：缺少 `name`
- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：创建失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/tasks" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "巡检任务",
    "description": "每日巡检"
  }'
```

## `[GET] /api/nav/tasks/{task_id}`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 任务 ID |

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "获取任务成功",
  "data": {
    "id": 1,
    "name": "巡检任务"
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：任务不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/tasks/1" \
  -H "Authorization: Bearer <token>"
```

## `[PUT] /api/nav/tasks/{task_id}`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 任务 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 新任务名称 |
| `description` | 否 | string | - | 新任务描述 |

### 请求示例

```json
{
  "name": "巡检任务-v2",
  "description": "更新后的任务描述"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "更新任务成功",
  "data": {
    "id": 1
  }
}
```

### 错误响应

- HTTP `400`：请求体为空或字段无效
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：任务不存在
- HTTP `500`：更新失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/tasks/1" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "巡检任务-v2",
    "description": "更新后的任务描述"
  }'
```

## `[DELETE] /api/nav/tasks/{task_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 任务 ID |

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "删除任务成功",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：任务不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/tasks/1" \
  -H "Authorization: Bearer <token>"
```

## `[PUT] /api/nav/tasks/{task_id}/program`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 任务 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `program` | 是 | object | - | Blockly 程序内容 |

### 请求示例

```json
{
  "program": {
    "blocks": {
      "languageVersion": 0,
      "blocks": []
    }
  }
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "保存程序成功",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `program`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：任务不存在
- HTTP `500`：保存失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/tasks/1/program" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "program": {
      "blocks": {
        "languageVersion": 0,
        "blocks": []
      }
    }
  }'
```

## `[GET] /api/nav/tasks/{task_id}/export`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/octet-stream`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 任务 ID |

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`
- 返回任务包下载文件

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：任务不存在
- HTTP `500`：导出失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/tasks/1/export" \
  -H "Authorization: Bearer <token>" \
  -o task-1.zip
```

## `[POST] /api/nav/tasks/import`

### 请求方式与格式

- Method：`POST`
- Content-Type：`multipart/form-data`

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `file` | 是 | file | - | 任务包文件 |

### 请求示例

- 上传任务包文件

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "导入任务成功",
  "data": {
    "id": 2
  }
}
```

### 错误响应

- HTTP `400`：缺少上传文件
- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：导入失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/tasks/import" \
  -H "Authorization: Bearer <token>" \
  -F "file=@/path/to/task.zip"
```

## `[POST] /api/nav/tasks/{task_id}/run`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 任务 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `flag` | 否 | string | - | 任务执行标记 |
| `dry_run` | 否 | boolean | `false` | 是否只生成执行计划 |
| `mock_ai` | 否 | string | `"yes"` | 是否使用模拟 AI 流程 |

### 请求示例

```json
{
  "flag": "group_a",
  "dry_run": false,
  "mock_ai": "yes"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "已请求执行任务",
  "data": {
    "task_id": 1,
    "run_id": 7,
    "state": "pending"
  }
}
```

### 错误响应

- HTTP `400`：任务没有可执行程序
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：任务不存在
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/tasks/1/run" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "flag": "group_a",
    "dry_run": false,
    "mock_ai": "yes"
  }'
```

## `[POST] /api/nav/tasks/{task_id}/cancel`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 任务 ID |

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "取消任务成功",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：任务不存在
- HTTP `500`：取消失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/tasks/1/cancel" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/tasks/cancel_all`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "已取消所有任务",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：取消失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/tasks/cancel_all" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/tasks/runs/current`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "获取任务运行状态成功",
  "data": {
    "run_id": 7,
    "state": "running"
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/tasks/runs/current" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/tasks/runs/alert/current`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

- 无

#### Query

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `include_media` | 否 | integer | `0` | 是否附带媒体信息，传 `1` 表示启用 |

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "获取异常暂停状态成功",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/tasks/runs/alert/current?include_media=1" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/tasks/runs/alert/continue`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `run_id` | 是 | integer | - | 任务运行 ID |

### 请求示例

```json
{
  "run_id": 12
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "继续执行成功",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `run_id`
- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/tasks/runs/alert/continue" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "run_id": 12
  }'
```

## `[POST] /api/nav/tasks/runs/alert/keep_paused`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "已保持暂停状态",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/tasks/runs/alert/keep_paused" \
  -H "Authorization: Bearer <token>"
```
