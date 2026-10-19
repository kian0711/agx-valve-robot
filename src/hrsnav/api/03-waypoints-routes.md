# 路点与录制路线接口

## 基础地址

- `http://<host>:8888/api/nav`

## `[GET] /api/nav/maps/{map_id}/waypoints`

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
- HTTP `404`：地图不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/waypoints?summary=true" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/{map_id}/waypoints`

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
| `name` | 是 | string | - | 路点名称 |
| `point` | 是 | object | - | 路点位姿 |
| `distance_tolerance` | 否 | number | - | 位置容差 |
| `angle_tolerance` | 否 | number | - | 角度容差 |
| `speed` | 否 | number | - | 通过速度 |
| `order` | 否 | integer | - | 排序序号 |
| `obstacle_handling` | 否 | string | - | 避障策略 |
| `type` | 否 | string | - | 路点类型 |

### 请求示例

```json
{
  "name": "WP-101",
  "point": {
    "x": 1.0,
    "y": 2.0,
    "z": 0.0,
    "roll": 0.0,
    "pitch": 0.0,
    "yaw": 0.0
  },
  "distance_tolerance": 0.1,
  "angle_tolerance": 5.0,
  "speed": 0.8,
  "order": 1,
  "obstacle_handling": "bypass",
  "type": "dock"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "id": 101
  }
}
```

### 错误响应

- HTTP `400`：缺少 `name` 或 `point`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：创建失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/waypoints" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "WP-101",
    "point": {
      "x": 1.0,
      "y": 2.0,
      "z": 0.0,
      "roll": 0.0,
      "pitch": 0.0,
      "yaw": 0.0
    },
    "distance_tolerance": 0.1,
    "angle_tolerance": 5.0,
    "speed": 0.8,
    "order": 1,
    "obstacle_handling": "bypass",
    "type": "dock"
  }'
```

## `[POST] /api/nav/maps/{map_id}/waypoints/current_position`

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
| `name` | 否 | string | - | 路点名称 |
| `distance_tolerance` | 否 | number | - | 位置容差 |
| `angle_tolerance` | 否 | number | - | 角度容差 |
| `speed` | 否 | number | - | 通过速度 |
| `order` | 否 | integer | - | 排序序号 |
| `obstacle_handling` | 否 | string | - | 避障策略 |
| `type` | 否 | string | - | 路点类型 |

### 请求示例

```json
{
  "name": "WP-current",
  "speed": 0.8,
  "obstacle_handling": "bypass"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "id": 102
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：创建失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/waypoints/current_position" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "WP-current",
    "speed": 0.8,
    "obstacle_handling": "bypass"
  }'
```

## `[GET] /api/nav/maps/{map_id}/waypoints/{waypoint_id}`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `waypoint_id` | 是 | integer | - | 路点 ID |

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
    "id": 101,
    "name": "WP-101"
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：路点不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/waypoints/101" \
  -H "Authorization: Bearer <token>"
```

## `[PUT] /api/nav/maps/{map_id}/waypoints/{waypoint_id}`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `waypoint_id` | 是 | integer | - | 路点 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 新路点名称 |
| `speed` | 否 | number | - | 新速度 |
| `distance_tolerance` | 否 | number | - | 位置容差 |
| `angle_tolerance` | 否 | number | - | 角度容差 |
| `obstacle_handling` | 否 | string | - | 避障策略 |

### 请求示例

```json
{
  "name": "WP-101-updated",
  "speed": 0.9,
  "distance_tolerance": 0.1,
  "angle_tolerance": 5.0,
  "obstacle_handling": "stop"
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "id": 101
  }
}
```

### 错误响应

- HTTP `400`：参数格式错误
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：路点不存在
- HTTP `500`：更新失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/maps/1/waypoints/101" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "WP-101-updated",
    "speed": 0.9,
    "distance_tolerance": 0.1,
    "angle_tolerance": 5.0,
    "obstacle_handling": "stop"
  }'
```

## `[DELETE] /api/nav/maps/{map_id}/waypoints/{waypoint_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `waypoint_id` | 是 | integer | - | 路点 ID |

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
- HTTP `404`：路点不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/1/waypoints/101" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/{map_id}/dock_waypoint`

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
    "waypoint_id": 101
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/dock_waypoint" \
  -H "Authorization: Bearer <token>"
```

## `[PUT] /api/nav/maps/{map_id}/dock_waypoint`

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
| `waypoint_id` | 是 | integer | - | 回充点路点 ID |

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
  "code": 0,
  "msg": "ok",
  "data": null
}
```

### 错误响应

- HTTP `400`：缺少 `waypoint_id`
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图或路点不存在
- HTTP `500`：设置失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/maps/1/dock_waypoint" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "waypoint_id": 101
  }'
```

## `[DELETE] /api/nav/maps/{map_id}/dock_waypoint`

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
- HTTP `500`：清除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/1/dock_waypoint" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/{map_id}/recorded_routes/recording/start`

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
- HTTP `409`：当前状态不允许录制
- HTTP `500`：启动失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/recorded_routes/recording/start" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/{map_id}/recorded_routes/recording`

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
    "recording": true
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/recorded_routes/recording" \
  -H "Authorization: Bearer <token>"
```

## `[DELETE] /api/nav/maps/{map_id}/recorded_routes/recording`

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
- HTTP `500`：取消失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/1/recorded_routes/recording" \
  -H "Authorization: Bearer <token>"
```

## `[POST] /api/nav/maps/{map_id}/recorded_routes/recording/save`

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
| `name` | 是 | string | - | 路线名称 |
| `default_obstacle_handling` | 否 | string | - | 默认避障策略 |
| `default_speed` | 否 | number | - | 默认速度 |
| `default_distance_tolerance` | 否 | number | - | 默认位置容差 |
| `default_angle_tolerance` | 否 | number | - | 默认角度容差 |

### 请求示例

```json
{
  "name": "厂区东线",
  "default_obstacle_handling": "bypass",
  "default_speed": 0.8,
  "default_distance_tolerance": 0.1,
  "default_angle_tolerance": 0.5
}
```

### 成功响应

- HTTP `200`

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "route_id": 3
  }
}
```

### 错误响应

- HTTP `400`：缺少 `name` 或路线点数不足
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：保存失败

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/maps/1/recorded_routes/recording/save" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "厂区东线",
    "default_obstacle_handling": "bypass",
    "default_speed": 0.8,
    "default_distance_tolerance": 0.1,
    "default_angle_tolerance": 0.5
  }'
```

## `[GET] /api/nav/maps/{map_id}/recorded_routes`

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
  "data": []
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：地图不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/recorded_routes" \
  -H "Authorization: Bearer <token>"
```

## `[GET] /api/nav/maps/{map_id}/recorded_routes/{route_id}`

### 请求方式与格式

- Method：`GET`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `route_id` | 是 | integer | - | 路线 ID |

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
    "id": 3,
    "name": "厂区东线"
  }
}
```

### 错误响应

- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：路线不存在
- HTTP `500`：查询失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/maps/1/recorded_routes/3" \
  -H "Authorization: Bearer <token>"
```

## `[PUT] /api/nav/maps/{map_id}/recorded_routes/{route_id}`

### 请求方式与格式

- Method：`PUT`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `route_id` | 是 | integer | - | 路线 ID |

#### Query

- 无

#### Body

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | 否 | string | - | 新路线名称 |
| `default_obstacle_handling` | 否 | string | - | 默认避障策略 |
| `default_speed` | 否 | number | - | 默认速度 |
| `default_distance_tolerance` | 否 | number | - | 默认位置容差 |
| `default_angle_tolerance` | 否 | number | - | 默认角度容差 |
| `is_active` | 否 | boolean | - | 是否启用 |

### 请求示例

```json
{
  "name": "厂区东线-v2",
  "default_obstacle_handling": "stop",
  "default_speed": 0.6,
  "default_distance_tolerance": 0.15,
  "default_angle_tolerance": 0.5,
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
    "id": 3
  }
}
```

### 错误响应

- HTTP `400`：参数格式错误
- HTTP `401`：未登录或 Token 已失效
- HTTP `404`：路线不存在
- HTTP `500`：更新失败

### Curl 示例

```bash
curl -X PUT "http://<host>:8888/api/nav/maps/1/recorded_routes/3" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "厂区东线-v2",
    "default_obstacle_handling": "stop",
    "default_speed": 0.6,
    "default_distance_tolerance": 0.15,
    "default_angle_tolerance": 0.5,
    "is_active": true
  }'
```

## `[DELETE] /api/nav/maps/{map_id}/recorded_routes/{route_id}`

### 请求方式与格式

- Method：`DELETE`
- Content-Type：`application/json`

### 参数定义

#### Path

| 参数 | 必填 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `map_id` | 是 | integer | - | 地图 ID |
| `route_id` | 是 | integer | - | 路线 ID |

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
- HTTP `404`：路线不存在
- HTTP `500`：删除失败

### Curl 示例

```bash
curl -X DELETE "http://<host>:8888/api/nav/maps/1/recorded_routes/3" \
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
| `speed` | 否 | number | - | 执行速度 |
| `distance_tolerance` | 否 | number | - | 位置容差 |
| `angle_tolerance` | 否 | number | - | 角度容差 |
| `start_leg_distance_thresh` | 否 | number | - | 起始段距离阈值 |

### 请求示例

```json
{
  "route_id": 3,
  "obstacle_handling": "bypass",
  "speed": 0.7,
  "distance_tolerance": 0.1,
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
    "route_id": 3,
    "obstacle_handling": "bypass",
    "speed": 0.7,
    "distance_tolerance": 0.1,
    "angle_tolerance": 0.5,
    "start_leg_distance_thresh": 0.5
  }'
```
