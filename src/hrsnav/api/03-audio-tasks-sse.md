# 音频任务与流式返回接口

## 基础地址

- `http://<host>:8888/api/nav`

## `[GET] /api/nav/audio_tasks`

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
  "msg": "获取音频任务列表成功",
  "data": []
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/audio_tasks" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/audio_tasks`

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
| `name` | 是 | string | - | 音频任务名称 |
| `description` | 否 | string | `""` | 音频任务描述 |
| `key` | 否 | string | 自动生成 | 触发该任务的唯一标识 |

### 请求示例

```json
{
  "name": "语音迎宾",
  "description": "访客触发播报",
  "key": "welcome01"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "创建音频任务成功",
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
curl -X POST "http://<host>:8888/api/nav/audio_tasks" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "语音迎宾",
    "description": "访客触发播报",
    "key": "welcome01"
  }'
```

## `[GET] /api/nav/audio_tasks/{task_id}`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 音频任务 ID |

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
  "msg": "获取音频任务成功",
  "data": {
    "id": 1,
    "name": "语音迎宾"
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：音频任务不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/audio_tasks/1" \
  -H "Authorization: Bearer <token>"
```

## `[PUT] /api/nav/audio_tasks/{task_id}`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 音频任务 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 新名称 |
| `description` | 否 | string | - | 新描述 |
| `key` | 否 | string | - | 新触发标识 |

### 请求示例

```json
{
  "name": "语音迎宾-v2",
  "description": "更新后的描述",
  "key": "welcome02"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "更新音频任务成功",
  "data": {
    "id": 1
  }
}
```

### 错误响应

- HTTP `400`：参数格式错误
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：音频任务不存在
- HTTP `500`：更新失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/audio_tasks/1" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "语音迎宾-v2",
    "description": "更新后的描述",
    "key": "welcome02"
  }'
```

## `[DELETE] /api/nav/audio_tasks/{task_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 音频任务 ID |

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
  "msg": "删除音频任务成功",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：音频任务不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/audio_tasks/1" \
  -H "Authorization: Bearer <token>"
```

## `[PUT] /api/nav/audio_tasks/{task_id}/program`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | 是 | integer | - | 音频任务 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `program` | 是 | object | - | 音频任务程序内容 |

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
- HTTP `404`：音频任务不存在
- HTTP `500`：保存失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/audio_tasks/1/program" \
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

## `[POST] /api/nav/audio_tasks/trigger`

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
| `key` | 是 | string | - | 音频任务触发标识 |
| `text` | 否 | string | `""` | 传给任务的输入文本 |

### 请求示例

```json
{
  "key": "welcome01",
  "text": "有人来了"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "触发成功",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `key`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：音频任务不存在
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/audio_tasks/trigger" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "key": "welcome01",
    "text": "有人来了"
  }'
```

## `[POST] /api/nav/audio_tasks/run_stream`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`
- Response-Type：`text/event-stream`

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `key` | 是 | string | - | 音频任务触发标识 |
| `text` | 否 | string | `""` | 流式执行输入文本 |

### 请求示例

```json
{
  "key": "welcome01",
  "text": "请播报访客欢迎词"
}
```

### 成功响应

- HTTP `200`
- 返回 `text/event-stream; charset=utf-8`

```text
data: {"event":"message","answer":"欢迎光临"}

data: {"event":"done"}
```

### 错误响应

- HTTP `400`：缺少 `key`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：音频任务不存在
- HTTP `500`：流式执行失败

### Curl 示例

```bash
curl -N -X POST "http://<host>:8888/api/nav/audio_tasks/run_stream" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "key": "welcome01",
    "text": "请播报访客欢迎词"
  }'
```
