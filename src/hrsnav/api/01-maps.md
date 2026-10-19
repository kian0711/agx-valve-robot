# 地图接口

## 基础地址

- `http://<host>:8888/api/nav`

## 说明

- 地图相关 JSON 接口默认需要 `Authorization: Bearer <token>`
- 未特殊说明时，成功返回通常为 `{"code":0,"msg":"ok","data":...}`

## `[POST] /api/nav/maps/create`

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
| `name` | 是 | string | - | 地图名称 |
| `env_type` | 是 | string | - | 地图环境类型，支持 `indoor`、`outdoor`、`mixed` |
| `description` | 否 | string | `""` | 地图描述 |
| `init_method` | 否 | string | - | 初始化方式 |

### 请求示例

```json
{
  "name": "factory_a",
  "env_type": "indoor",
  "description": "A区室内地图",
  "init_method": "rtk"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "map_id": 1
  }
}
```

### 错误响应

- HTTP `400`：缺少 `name` 或 `env_type`
- HTTP `401`：未登录或 Token 已失效
- HTTP `409`：当前状态不允许建图
- HTTP `500`：建图请求失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/create" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "factory_a",
    "env_type": "indoor",
    "description": "A区室内地图",
    "init_method": "rtk"
  }'
```

## `[POST] /api/nav/maps/create/cancel`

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
| `map_id` | 否 | integer | - | 未保存地图记录 ID，可用于清理建图记录 |

### 请求示例

```json
{
  "map_id": 1
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：取消建图失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/create/cancel" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "map_id": 1
  }'
```

## `[POST] /api/nav/maps/lidar_cover/calibrate`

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
| `timeout_sec` | 否 | number | - | 标定超时时间 |
| `preview_timeout_sec` | 否 | number | - | 预览超时时间 |
| `env_type` | 否 | string | - | 环境类型 |

### 请求示例

```json
{
  "timeout_sec": 25,
  "preview_timeout_sec": 8,
  "env_type": "indoor"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {}
}
```

### 错误响应

- HTTP `400`：参数格式错误
- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：标定失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/lidar_cover/calibrate" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "timeout_sec": 25,
    "preview_timeout_sec": 8,
    "env_type": "indoor"
  }'
```

## `[POST] /api/nav/maps/create/finish`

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
| `map_id` | 是 | integer | - | 待保存地图 ID |

### 请求示例

```json
{
  "map_id": 1
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "map_id": 1
  }
}
```

### 错误响应

- HTTP `400`：缺少 `map_id`
- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：保存地图失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/create/finish" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "map_id": 1
  }'
```

## `[POST] /api/nav/maps/{map_id}/continue_start`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 续建目标地图 ID |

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
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `409`：当前状态不允许续建
- HTTP `500`：续建启动失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/continue_start" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/{map_id}/continue_save`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 续建目标地图 ID |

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
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `409`：当前没有进行中的续建会话
- HTTP `500`：续建保存失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/continue_save" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/list`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

- 无

#### Query

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | 否 | integer | - | 按地图 ID 过滤 |
| `summary` | 否 | boolean | - | 是否返回精简字段 |

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": []
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/list?summary=true" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/{map_id}`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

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
  "msg": "ok",
  "data": {
    "id": 1,
    "name": "factory_a"
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1" \
  -H "Authorization: Bearer <token>"
```

## `[PUT] /api/nav/maps/{map_id}`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 新地图名称 |
| `init_method` | 否 | string | - | 初始化方式 |
| `preset_start_point` | 否 | string | - | 预设起点 JSON 字符串 |
| `description` | 否 | string | - | 地图描述 |

### 请求示例

```json
{
  "name": "factory_a_v2",
  "init_method": "preset",
  "preset_start_point": "{\"x\":0,\"y\":0,\"z\":0,\"roll\":0,\"pitch\":0,\"yaw\":0}",
  "description": "更新后的地图说明"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "id": 1
  }
}
```

### 错误响应

- HTTP `400`：参数格式错误
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：更新失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/maps/1" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "factory_a_v2",
    "init_method": "preset",
    "preset_start_point": "{\"x\":0,\"y\":0,\"z\":0,\"roll\":0,\"pitch\":0,\"yaw\":0}",
    "description": "更新后的地图说明"
  }'
```

## `[DELETE] /api/nav/maps/{map_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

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
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/1" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/{map_id}/2d_map`

### 请求方式与格式

- Method：`GET`
- Content-Type：`image/png`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`
- 返回 `image/png`

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：地图渲染失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/2d_map" \
  -H "Authorization: Bearer <token>" \
  -o map-1.png
```

## `[GET] /api/nav/maps/{map_id}/3d_map`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/octet-stream`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`
- 返回 3D 地图二进制文件

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：导出失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/3d_map" \
  -H "Authorization: Bearer <token>" \
  -o map-1.3d
```

## `[GET] /api/nav/maps/{map_id}/show_3d`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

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
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：显示失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/show_3d" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/{map_id}/show_3d`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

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
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：显示失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/show_3d" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/{map_id}/export`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/zip`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

#### Query

- 无

#### Body

- 无

### 请求示例

- 无

### 成功响应

- HTTP `200`
- 返回 `.navmap.zip` 下载文件

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：导出失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/export" \
  -H "Authorization: Bearer <token>" \
  -o map-1.navmap.zip
```

## `[POST] /api/nav/maps/import`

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
| `file` | 是 | file | - | 地图包文件 |

### 请求示例

- 上传 `.navmap.zip` 文件

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "map_id": 1
  }
}
```

### 错误响应

- HTTP `400`：缺少上传文件
- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：导入失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/import" \
  -H "Authorization: Bearer <token>" \
  -F "file=@/path/to/map.navmap.zip"
```

## `[GET] /api/nav/maps/trash`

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
  "msg": "ok",
  "data": []
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/trash" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/trash/{trash_id}/restore`

### 请求方式与格式

- Method：`POST`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `trash_id` | 是 | integer | - | 回收站记录 ID |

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
  "msg": "ok",
  "data": {
    "map_id": 2
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：回收站记录不存在
- HTTP `500`：恢复失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/trash/1/restore" \
  -H "Authorization: Bearer <token>"
```

## `[DELETE] /api/nav/maps/trash/{trash_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `trash_id` | 是 | integer | - | 回收站记录 ID |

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
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：回收站记录不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/trash/1" \
  -H "Authorization: Bearer <token>"
```
