# 鉴权与访问总览

## 基础地址

- HTTP：`http://<host>:8888/api/nav`
- WebSocket：`ws://<host>:8888/api/nav/ws`


## Token 使用方式

HTTP 请求推荐使用：

```http
Authorization: Bearer <token>
```

兼容旧方式：

```http
token: <token>
```

也支持 Cookie：

- `auth_token=<token>`

WebSocket 支持：

- Header：`Authorization: Bearer <token>`
- Header：`token: <token>`
- Cookie：`auth_token=<token>`
- Query：`?token=<token>`



## 接口详情

## `[POST] /api/nav/login`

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
| `username` | 是 | string | - | 登录用户名 |
| `password` | 是 | string | - | 登录密码 |

### 请求示例

```json
{
  "username": "<username>",
  "password": "<password>"
}
```

### 成功响应

- HTTP `200`

```json
{
  "message": "登录成功",
  "token": "<token>",
  "username": "<username>",
  "expires_at": "2026-05-17T03:21:45Z"
}
```

### 错误响应

- HTTP `400`：缺少 `username` 或 `password`
- HTTP `401`：用户名或密码错误
- HTTP `404`：用户不存在
- HTTP `500`：登录服务异常

```json
{
  "error": "用户名或密码错误"
}
```

### Curl 示例

```bash
curl -X POST "http://<host>:8888/api/nav/login" \
  -H "Content-Type: application/json" \
  -d '{
    "username": "<username>",
    "password": "<password>"
  }'
```

## `[GET] /api/nav/user_info`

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
  "username": "<username>",
  "role": "user",
  "iat": 1747360000,
  "exp": 1747446400,
  "expires_at": "2026-05-17T03:21:45Z"
}
```

### 错误响应

- HTTP `401`：未登录、Token 无效或 Token 已过期

```json
{
  "error": "Token expired"
}
```

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/user_info" \
  -H "Authorization: Bearer <token>"
```
