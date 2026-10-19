# 导航接口

## 基础地址

- `http://<host>:8888/api/nav`


## 说明

- 导航相关接口默认需要 `Authorization: Bearer <token>`
- 成功返回通常为 `{"code":200,"msg":"ok","data":null}` 或 `{"code":0,"msg":"ok","data":...}`

## `[POST] /api/nav/nav/start`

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
| `map_id` | 是 | integer | - | 目标地图 ID |
| `waypoint_ids` | 否 | array[integer] | `[]` | 启动后关联路点集合 |
| `silent` | 否 | boolean | `false` | 是否静默启动 |

### 请求示例

```json
{
  "map_id": 1,
  "waypoint_ids": [101, 102],
  "silent": false
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `map_id`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `409`：当前状态不允许启动导航
- HTTP `500`：导航启动失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/start" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "map_id": 1,
    "waypoint_ids": [101, 102],
    "silent": false
  }'
```

## `[POST] /api/nav/nav/stop`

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
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：停止导航失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/stop" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/nav/goto_waypoint`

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
| `waypoint_id` | 是 | integer | - | 目标路点 ID |

### 请求示例

```json
{
  "waypoint_id": 101
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `waypoint_id`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：路点不存在
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/goto_waypoint" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "waypoint_id": 101
  }'
```

## `[POST] /api/nav/nav/goto_point`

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
| `x` | 是 | number | - | 目标 X 坐标 |
| `y` | 是 | number | - | 目标 Y 坐标 |
| `yaw` | 否 | number | - | 航向角 |
| `speed` | 否 | number | - | 运动速度 |
| `distance_tolerance` | 否 | number | - | 位置容差 |
| `angle_tolerance` | 否 | number | - | 角度容差 |
| `obstacle_handling` | 否 | string | - | 避障策略 |
| `target_id` | 否 | integer | - | 业务目标 ID |

### 请求示例

```json
{
  "x": 1.2,
  "y": 3.4,
  "yaw": 1.57,
  "speed": 0.7,
  "distance_tolerance": 0.1,
  "angle_tolerance": 0.5,
  "obstacle_handling": "bypass",
  "target_id": 20260516001
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `x` 或 `y`
- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/goto_point" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "x": 1.2,
    "y": 3.4,
    "yaw": 1.57,
    "speed": 0.7,
    "distance_tolerance": 0.1,
    "angle_tolerance": 0.5,
    "obstacle_handling": "bypass",
    "target_id": 20260516001
  }'
```

## `[POST] /api/nav/nav/dock_to_waypoint`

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
| `waypoint_id` | 是 | integer | - | 目标路点 ID |
| `speed` | 否 | number | - | 运动速度 |
| `distance_tolerance` | 否 | number | - | 位置容差 |
| `angle_tolerance` | 否 | number | - | 角度容差 |
| `obstacle_handling` | 否 | string | - | 避障策略 |

### 请求示例

```json
{
  "waypoint_id": 101,
  "speed": 0.6,
  "distance_tolerance": 0.1,
  "angle_tolerance": 0.5,
  "obstacle_handling": "bypass"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `waypoint_id`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：路点不存在
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/dock_to_waypoint" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "waypoint_id": 101,
    "speed": 0.6,
    "distance_tolerance": 0.1,
    "angle_tolerance": 0.5,
    "obstacle_handling": "bypass"
  }'
```

## `[POST] /api/nav/nav/stop_goto_waypoint`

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
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/stop_goto_waypoint" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/nav/pause_goto_waypoint`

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
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/pause_goto_waypoint" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/nav/resume_goto_waypoint`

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
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/resume_goto_waypoint" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/nav/current_position`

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
  "data": {
    "x": 0.0,
    "y": 0.0,
    "yaw": 0.0
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/nav/current_position" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/nav/state`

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
  "data": {}
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/nav/state" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/nav/estop_state`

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
  "data": {
    "estop": false
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/nav/estop_state" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/nav/follow_recorded_route`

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
| `route_id` | 是 | integer | - | 录制路线 ID |
| `obstacle_handling` | 否 | string | - | 避障策略 |
| `speed` | 否 | number | - | 默认速度 |
| `distance_tolerance` | 否 | number | - | 位置容差 |
| `angle_tolerance` | 否 | number | - | 角度容差 |
| `start_leg_distance_thresh` | 否 | number | - | 起始段距离阈值 |

### 请求示例

```json
{
  "route_id": 5,
  "obstacle_handling": "bypass",
  "speed": 0.8,
  "distance_tolerance": 0.15,
  "angle_tolerance": 0.5,
  "start_leg_distance_thresh": 0.5
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 200,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `route_id`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：路线不存在
- HTTP `500`：执行失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/nav/follow_recorded_route" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "route_id": 5,
    "obstacle_handling": "bypass",
    "speed": 0.8,
    "distance_tolerance": 0.15,
    "angle_tolerance": 0.5,
    "start_leg_distance_thresh": 0.5
  }'
```
