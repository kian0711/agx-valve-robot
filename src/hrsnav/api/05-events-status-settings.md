# 事件、状态、设置与品牌接口

## 基础地址

- `http://<host>:8888/api/nav`

## 事件

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/events/poll` | 轮询事件，支持 `timeout?`, `since?` |
| `GET` | `/events/history` | 历史事件，支持 `limit?`, `since?` |
| `GET` | `/events/state` | 当前导航或建图状态汇总 |
| `POST` | `/events/wait_arrival` | 等待到达指定路点 |
| `POST` | `/events/wait_nav_started` | 等待导航启动 |

### `POST /events/wait_arrival`

```json
{
  "waypoint_id": 101,
  "timeout": 120
}
```

### `POST /events/wait_nav_started`

```json
{
  "timeout": 60
}
```

## 状态

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/nav/current_position` | 当前位置 |
| `GET` | `/nav/state` | 当前导航状态 |
| `GET` | `/nav/estop_state` | 急停状态 |

## 设置

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/settings` | 获取可见设置列表 |
| `GET` | `/setting/{name}` | 获取单个设置 |
| `POST` | `/setting` | 新增设置 |
| `PUT` | `/setting/{name}` | 更新设置 |
| `DELETE` | `/setting/{name}` | 删除设置 |
| `GET` | `/device_id` | 设备 ID |
| `GET` | `/system/info` | 系统信息、磁盘、运行时长等信息 |

## 品牌接口

以下接口无需登录：

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/branding` | 获取品牌配置 |
| `GET` | `/branding/logo` | 获取品牌 Logo |
| `GET` | `/branding/logo/{version}` | 获取带版本号的 Logo |

`GET /branding` 返回示例：

```json
{
  "code": 0,
  "data": {
    "title": "导航系统",
    "logo_url": "/api/nav/branding/logo/1715830583000",
    "logo_version": "1715830583000",
    "display_mode": "both",
    "show_logo": true,
    "show_title": true
  }
}
```

## 常见错误

- `400`：参数缺失或格式错误
- `404`：设置项不存在
- `500`：查询或保存失败

## curl 示例

### 轮询事件

```bash
curl "http://<host>:8888/api/nav/events/poll?timeout=30" \
  -H "Authorization: Bearer <token>"
```

### 等待到达路点

```bash
curl -X POST "http://<host>:8888/api/nav/events/wait_arrival" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "waypoint_id": 101,
    "timeout": 120
  }'
```

### 查询系统信息

```bash
curl "http://<host>:8888/api/nav/system/info" \
  -H "Authorization: Bearer <token>"
```

### 获取品牌信息

```bash
curl "http://<host>:8888/api/nav/branding"
```
