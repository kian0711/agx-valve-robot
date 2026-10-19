# 区域接口

## 基础地址

- `http://<host>:8888/api/nav`

## 说明

- 三类区域均使用多边形点集 `points`
- 列表接口都支持 `include_inactive=true`

## `[GET] /api/nav/maps/{map_id}/forbidden_zones`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

#### Query

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `include_inactive` | 否 | boolean | `false` | 是否包含未启用区域 |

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
- HTTP `404`：地图不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/forbidden_zones?include_inactive=true" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/{map_id}/forbidden_zones`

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

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 区域名称 |
| `points` | 是 | array[object] | - | 多边形顶点数组 |
| `z_min` | 是 | number | - | 最小高度 |
| `z_max` | 是 | number | - | 最大高度 |
| `is_active` | 否 | boolean | `true` | 是否启用 |

### 请求示例

```json
{
  "name": "forbid-1",
  "points": [
    {"x": 1, "y": 1},
    {"x": 2, "y": 1},
    {"x": 2, "y": 2}
  ],
  "z_min": 0,
  "z_max": 2,
  "is_active": true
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

- HTTP `400`：缺少 `points`、`z_min` 或 `z_max`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：保存失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/forbidden_zones" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "forbid-1",
    "points": [
      {"x": 1, "y": 1},
      {"x": 2, "y": 1},
      {"x": 2, "y": 2}
    ],
    "z_min": 0,
    "z_max": 2,
    "is_active": true
  }'
```

## `[PUT] /api/nav/maps/{map_id}/forbidden_zones/{zone_id}`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `zone_id` | 是 | integer | - | 区域 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 区域名称 |
| `z_min` | 否 | number | - | 最小高度 |
| `z_max` | 否 | number | - | 最大高度 |
| `is_active` | 否 | boolean | - | 是否启用 |

### 请求示例

```json
{
  "name": "forbid-1-v2",
  "z_min": 0,
  "z_max": 3,
  "is_active": true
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
- HTTP `404`：区域不存在
- HTTP `500`：更新失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/maps/1/forbidden_zones/1" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "forbid-1-v2",
    "z_min": 0,
    "z_max": 3,
    "is_active": true
  }'
```

## `[DELETE] /api/nav/maps/{map_id}/forbidden_zones/{zone_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `zone_id` | 是 | integer | - | 区域 ID |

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
- HTTP `404`：区域不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/1/forbidden_zones/1" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/{map_id}/slow_zones`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

#### Query

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `include_inactive` | 否 | boolean | `false` | 是否包含未启用区域 |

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
- HTTP `404`：地图不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/slow_zones?include_inactive=true" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/{map_id}/slow_zones`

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

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 区域名称 |
| `points` | 是 | array[object] | - | 多边形顶点数组 |
| `z_min` | 是 | number | - | 最小高度 |
| `z_max` | 是 | number | - | 最大高度 |
| `speed_limit` | 是 | number | - | 限速值 |
| `is_active` | 否 | boolean | `true` | 是否启用 |

### 请求示例

```json
{
  "name": "slow-1",
  "points": [
    {"x": 1, "y": 1},
    {"x": 2, "y": 1},
    {"x": 2, "y": 2}
  ],
  "z_min": 0,
  "z_max": 2,
  "speed_limit": 0.5,
  "is_active": true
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

- HTTP `400`：缺少 `points`、`z_min`、`z_max` 或 `speed_limit`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：保存失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/slow_zones" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "slow-1",
    "points": [
      {"x": 1, "y": 1},
      {"x": 2, "y": 1},
      {"x": 2, "y": 2}
    ],
    "z_min": 0,
    "z_max": 2,
    "speed_limit": 0.5,
    "is_active": true
  }'
```

## `[PUT] /api/nav/maps/{map_id}/slow_zones/{zone_id}`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `zone_id` | 是 | integer | - | 区域 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 区域名称 |
| `z_min` | 否 | number | - | 最小高度 |
| `z_max` | 否 | number | - | 最大高度 |
| `speed_limit` | 否 | number | - | 限速值 |
| `is_active` | 否 | boolean | - | 是否启用 |

### 请求示例

```json
{
  "name": "slow-1-v2",
  "z_min": 0,
  "z_max": 2,
  "speed_limit": 0.3,
  "is_active": true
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
- HTTP `404`：区域不存在
- HTTP `500`：更新失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/maps/1/slow_zones/1" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "slow-1-v2",
    "z_min": 0,
    "z_max": 2,
    "speed_limit": 0.3,
    "is_active": true
  }'
```

## `[DELETE] /api/nav/maps/{map_id}/slow_zones/{zone_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `zone_id` | 是 | integer | - | 区域 ID |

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
- HTTP `404`：区域不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/1/slow_zones/1" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/{map_id}/stop_zones`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |

#### Query

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `include_inactive` | 否 | boolean | `false` | 是否包含未启用区域 |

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
- HTTP `404`：地图不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/stop_zones?include_inactive=true" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/{map_id}/stop_zones`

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

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 区域名称 |
| `points` | 是 | array[object] | - | 多边形顶点数组 |
| `z_min` | 是 | number | - | 最小高度 |
| `z_max` | 是 | number | - | 最大高度 |
| `is_active` | 否 | boolean | `true` | 是否启用 |

### 请求示例

```json
{
  "name": "stop-1",
  "points": [
    {"x": 1, "y": 1},
    {"x": 2, "y": 1},
    {"x": 2, "y": 2}
  ],
  "z_min": 0,
  "z_max": 2,
  "is_active": true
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

- HTTP `400`：缺少 `points`、`z_min` 或 `z_max`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：保存失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/stop_zones" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "stop-1",
    "points": [
      {"x": 1, "y": 1},
      {"x": 2, "y": 1},
      {"x": 2, "y": 2}
    ],
    "z_min": 0,
    "z_max": 2,
    "is_active": true
  }'
```

## `[PUT] /api/nav/maps/{map_id}/stop_zones/{zone_id}`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `zone_id` | 是 | integer | - | 区域 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 区域名称 |
| `z_min` | 否 | number | - | 最小高度 |
| `z_max` | 否 | number | - | 最大高度 |
| `is_active` | 否 | boolean | - | 是否启用 |

### 请求示例

```json
{
  "name": "stop-1-v2",
  "z_min": 0,
  "z_max": 3,
  "is_active": true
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
- HTTP `404`：区域不存在
- HTTP `500`：更新失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/maps/1/stop_zones/1" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "stop-1-v2",
    "z_min": 0,
    "z_max": 3,
    "is_active": true
  }'
```

## `[DELETE] /api/nav/maps/{map_id}/stop_zones/{zone_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `zone_id` | 是 | integer | - | 区域 ID |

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
- HTTP `404`：区域不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/1/stop_zones/1" \
  -H "Authorization: Bearer <token>"
```
