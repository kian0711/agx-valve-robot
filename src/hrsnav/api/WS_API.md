# WebSocket 接口

## 入口概览

- `ws://<host>:8888/api/nav/ws/events`
- `ws://<host>:8888/api/nav/ws/audio`
- `ws://<host>:8888/api/nav/ws/cmd-joy`
- `ws://<host>:8888/api/rt`

## 鉴权

除 `/api/rt` 外，`/api/nav/ws/*` 默认都要求登录。

可选传递方式：

- Header：`Authorization: Bearer <token>`
- Header：`token: <token>`
- Cookie：`auth_token=<token>`
- Query：`?token=<token>`

鉴权失败时服务端会关闭连接，常见 close code 为：

- `1008`

## 1. 导航事件 `ws://<host>:8888/api/nav/ws/events`

### 用途

- 接收导航、建图、到达、停障等事件推送

### 特点

- 服务端只推送，客户端通常无需发送业务消息
- 建立连接后保持连接即可持续接收事件

### 典型推送

```json
{
  "event": "navigation_started",
  "event_code": 1002
}
```

```json
{
  "event": "Planner arrived",
  "event_code": 4,
  "target_id": 43
}
```

## 2. 语音对讲 `ws://<host>:8888/api/nav/ws/audio`

### 用途

- 浏览器与语音服务之间的双向音频通道

### 客户端发送事件

#### 建立语音连接

```json
{
  "type": "audio_connect",
  "data": {
    "device_id": "web_client_1"
  }
}
```

#### 断开语音连接

```json
{
  "type": "audio_disconnect",
  "data": {}
}
```

#### 开始说话

```json
{
  "type": "talk_start",
  "data": {}
}
```

#### 结束说话

```json
{
  "type": "talk_end",
  "data": {}
}
```

#### 上传音频

- 直接发送二进制 PCM 数据帧

### 服务端推送事件

#### 连接成功

```json
{
  "type": "audio_connected",
  "data": {
    "device_id": "web_client_1"
  }
}
```

#### 连接断开

```json
{
  "type": "audio_disconnected",
  "data": {}
}
```

#### 状态变化广播

```json
{
  "type": "audio_state_changed",
  "data": {
    "connected": true,
    "talking": false,
    "device_id": "web_client_1",
    "active_connections": 1
  }
}
```

#### 上游事件透传

```json
{
  "type": "audio_event",
  "data": {
    "type": "event",
    "event": "tts_start"
  }
}
```

#### 错误

```json
{
  "type": "audio_error",
  "data": {
    "error": "invalid message"
  }
}
```

### 二进制下行

- 当服务端收到音频下行数据时，会直接推送二进制 PCM 数据给前端

## 3. 遥控 `ws://<host>:8888/api/nav/ws/cmd-joy`

### 用途

- 前端通过 WebSocket 发送遥控命令

### 客户端发送

```json
{
  "type": "cmd_joy",
  "data": {
    "linear": {
      "x": 0.2,
      "y": 0.0
    },
    "angular": {
      "z": 0.1
    }
  }
}
```

### 服务端响应

```json
{
  "type": "response",
  "data": {
    "msg": "消息已收到",
    "code": 0,
    "data": null
  }
}
```

## 4. 实时通道 `ws://<host>:8888/api/rt`

该通道支持常见实时消息模式，例如：

- `subscribe`
- `unsubscribe`
- `advertise`
- `publish`
- `call_service`

### 订阅示例

```json
{
  "op": "subscribe",
  "topic": "/nav_event",
  "type": "std_msgs/msg/String"
}
```

### 发布示例

```json
{
  "op": "publish",
  "topic": "/cmd_vel",
  "msg": {
    "linear": { "x": 0.3, "y": 0.0, "z": 0.0 },
    "angular": { "x": 0.0, "y": 0.0, "z": 0.2 }
  }
}
```

## 命令行调试示例

WebSocket 业务收发不适合直接用 `curl` 完成，建议先用 `curl` 获取 Token，再用 `websocat` 或同类工具连接。

### 登录获取 Token

```bash
curl -X POST "http://<host>:8888/api/nav/login" \
  -H "Content-Type: application/json" \
  -d '{
    "username": "<username>",
    "password": "<password>"
  }'
```

### 订阅导航事件

```bash
websocat \
  -H="Authorization: Bearer <token>" \
  "ws://<host>:8888/api/nav/ws/events"
```

### 连接遥控通道

```bash
websocat \
  -H="Authorization: Bearer <token>" \
  "ws://<host>:8888/api/nav/ws/cmd-joy"
```

连接后可发送：

```json
{
  "type": "cmd_joy",
  "data": {
    "linear": { "x": 0.2, "y": 0.0 },
    "angular": { "z": 0.1 }
  }
}
```
