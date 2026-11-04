# 媒体、设备、网络与视频接口

## 基础地址

- `http://<host>:8888/api/nav`

## BGM / TTS / 系统音量

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/bgm/list` | 背景音列表 |
| `POST` | `/bgm/upload` | 上传背景音，字段 `file` |
| `POST` | `/bgm/delete` | 删除背景音 |
| `POST` | `/bgm/play` | 播放背景音 |
| `POST` | `/bgm/stop` | 停止背景音 |
| `GET` | `/bgm/status` | 背景音状态 |
| `GET` | `/audio/volume` | 输出音量状态 |
| `POST` | `/audio/volume` | 设置输出音量 |
| `POST` | `/tts/synthesize` | TTS 合成并存入背景音目录 |
| `POST` | `/tts/play` | TTS 合成后直接播放 |

### 播放背景音

```json
{
  "name": "demo.pcm",
  "volume": 0.8,
  "interval_seconds": 2.0
}
```

### 设置音量

```json
{
  "volume": 70,
  "muted": false
}
```

### TTS 合成保存

```json
{
  "text": "欢迎光临",
  "filename": "welcome"
}
```

说明：

- `filename` 不带 `.pcm` 时系统会自动补全
- 不传 `filename` 时会自动生成

## 语音对讲状态

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/audio/status` | 返回语音连接状态 |
| `GET` | `/audio/state` | 只返回当前语音状态 |

`GET /audio/status` 返回示例：

```json
{
  "code": 0,
  "data": {
    "connected": true,
    "talking": false,
    "device_id": "web_client_1",
    "active_connections": 1,
    "voice_ws_url": "<voice_ws_url>"
  }
}
```

## 灯光

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/light/list` | 灯光代码列表 |
| `POST` | `/light/set` | 设置灯光 |

### 设置灯光

```json
{
  "code": 11
}
```

或关闭：

```json
{
  "on": false
}
```

当前常用灯光代码：

- `11` 红灯常亮
- `12` 黄灯常亮
- `13` 绿灯常亮
- `21` 红灯慢闪
- `22` 黄灯慢闪
- `23` 绿灯慢闪
- `31` 红灯爆闪
- `32` 黄灯爆闪
- `33` 绿灯爆闪

## H1 动作

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/h1/motions` | 动作列表 |
| `POST` | `/h1/play` | 播放动作 |

### 播放动作

```json
{
  "filename": "wave.motion"
}
```

## 报告

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/reports/list` | 报告列表 |
| `GET` | `/reports/view/{report_id}` | 查看报告首页 |
| `GET` | `/reports/file/{report_id}/{filename}` | 访问报告静态文件 |
| `GET` | `/reports/pdf/{report_id}` | 导出 PDF，支持 `engine?=chromium|wk` |
| `DELETE` | `/reports/{report_id}` | 删除报告目录 |

## Wi-Fi 网络管理

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/network/wifi/status` | 当前连接状态 |
| `GET` | `/network/wifi/scan` | 扫描热点 |
| `GET` | `/network/wifi/saved` | 已保存网络 |
| `POST` | `/network/wifi/connect` | 连接热点 |
| `POST` | `/network/wifi/disconnect` | 断开热点 |
| `DELETE` | `/network/wifi/saved/{uuid}` | 删除已保存网络 |

### 连接 Wi-Fi

```json
{
  "ssid": "Office-WiFi",
  "password": "12345678"
}
```

## 视频录制与回看

| Method | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/videos/recordings/start` | 开始录像 |
| `POST` | `/videos/recordings/stop` | 停止录像 |
| `GET` | `/videos/recordings/status` | 录像状态 |
| `GET` | `/videos/sessions` | 录像会话列表 |
| `GET` | `/videos/sessions/{session_id}` | 录像会话详情 |
| `DELETE` | `/videos/sessions/{session_id}` | 删除录像会话 |
| `GET` | `/videos/assets/{asset_id}/download` | 下载录像文件 |
| `POST` | `/videos/playback/offer` | 视频回放 WebRTC offer/answer，走 `:8888` |
| `POST` | `/videos/playback/control` | 控制回放：播放、暂停、停止、跳转 |
| `GET` | `/videos/playback/state` | 查询回放状态 |

### WebRTC 入口说明

- 视频回放信令当前走：`http://<host>:8888/api/nav/videos/playback/offer`
- 实时主摄像头、云台、点云、路径的 WebRTC 信令当前不走 `:8888`
- 这些实时画面 / 数据通道的前端直连端口说明见 [camera.md](/home/mitu/gitlab/调试/nav_app/doc/api/camera.md)

### 开始录像

```json
{
  "selection": "front"
}
```

### 视频回放 offer

```json
{
  "asset_id": "asset_xxx",
  "start_ms": 0,
  "sdp": "v=0...",
  "type": "offer"
}
```

视频回放成功响应示例：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "playback_id": "pb_xxx",
    "duration_ms": 60000,
    "type": "answer",
    "sdp": "v=0..."
  }
}
```

### 视频回放控制

```json
{
  "playback_id": "pb_xxx",
  "action": "seek",
  "position_ms": 12000
}
```

## 常见错误

- `400`：缺少 `file`、`name`、`text` 或 `ssid`
- `404`：报告、视频会话或视频资源不存在
- `500`：媒体或系统服务不可用
- `503`：宿主机网络或录像服务不可用

## curl 示例

### 上传背景音

```bash
curl -X POST "http://<host>:8888/api/nav/bgm/upload" \
  -H "Authorization: Bearer <token>" \
  -F "file=@/path/to/demo.pcm"
```

### 直接播放 TTS

```bash
curl -X POST "http://<host>:8888/api/nav/tts/play" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "text": "欢迎光临"
  }'
```

### 扫描 Wi-Fi

```bash
curl "http://<host>:8888/api/nav/network/wifi/scan" \
  -H "Authorization: Bearer <token>"
```

### 开始录像

```bash
curl -X POST "http://<host>:8888/api/nav/videos/recordings/start" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "selection": "front"
  }'
```

### 建立视频回放 WebRTC 信令

```bash
curl -X POST "http://<host>:8888/api/nav/videos/playback/offer" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "asset_id": "asset_xxx",
    "start_ms": 0,
    "type": "offer",
    "sdp": "v=0..."
  }'
```
