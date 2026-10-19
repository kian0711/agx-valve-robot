# 实时画面与 WebRTC 接口说明

## 当前前端使用的入口

- HTTP 抓拍 / 拉流：`http://<host>:8888/api/nav/camera/*`
- 主摄像头 WebRTC 信令：`http://<host>:9003/offer`
- 云台可见光 WebRTC 信令：`http://<host>:9011/offer`
- 云台红外 WebRTC 信令：`http://<host>:9012/offer`
- 实时点云 WebRTC 信令：`http://<host>:9010/offer`
- 路径通道 WebRTC 信令：`http://<host>:9013/offer`
- 视频回放 WebRTC 信令仍走 `http://<host>:8888/api/nav/videos/playback/offer`，详见 [05-media-devices.md](/home/mitu/gitlab/调试/nav_app/doc/api/05-media-devices.md)


## `[GET] /api/nav/camera/stream`

### 请求方式与格式

- Method：`GET`
- Content-Type：无

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

- 无

### 请求示例

- 直接访问该地址即可持续拉取实时画面

### 成功响应

- HTTP `200`
- 返回流式二进制响应

### 错误响应

- HTTP `503`：当前没有可用画面
- HTTP `500`：图像处理失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/camera/stream" \
  -o live.mjpeg
```

## `[GET] /api/nav/camera/snapshot`

### 请求方式与格式

- Method：`GET`
- Content-Type：无

### 参数定义

#### Path

- 无

#### Query

- 无

#### Body

- 无

### 请求示例

- 直接访问该地址即可抓拍当前画面

### 成功响应

- HTTP `200`
- 返回 `image/jpeg`

### 错误响应

- HTTP `503`：当前没有可用画面
- HTTP `500`：图像处理失败

### Curl 示例

```bash
curl "http://<host>:8888/api/nav/camera/snapshot" \
  -o snapshot.jpg
```

## `[POST] http://<host>:9003/offer`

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
| `type` | 是 | string | - | 固定传 `offer` |
| `sdp` | 是 | string | - | 浏览器本地 `RTCPeerConnection` 生成的 SDP offer |

### 请求示例

```json
{
  "type": "offer",
  "sdp": "v=0..."
}
```

### 成功响应

- HTTP `200`

```json
{
  "type": "answer",
  "sdp": "v=0..."
}
```

### 错误响应

- HTTP `4xx/5xx`：SDP 不合法或信令服务不可用

### 说明

- 当前前端主摄像头预览直接向 `:9003` 发送 WebRTC offer
- 建连成功后，视频通过 WebRTC 媒体轨道下发

### Curl 示例

```bash
curl -X POST "http://<host>:9003/offer" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "offer",
    "sdp": "v=0..."
  }'
```

## `[POST] http://<host>:9011/offer`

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
| `type` | 是 | string | - | 固定传 `offer` |
| `sdp` | 是 | string | - | 浏览器本地 `RTCPeerConnection` 生成的 SDP offer |

### 请求示例

```json
{
  "type": "offer",
  "sdp": "v=0..."
}
```

### 成功响应

- HTTP `200`

```json
{
  "type": "answer",
  "sdp": "v=0..."
}
```

### 错误响应

- HTTP `4xx/5xx`：SDP 不合法或信令服务不可用

### 说明

- 当前前端云台可见光画面直接向 `:9011` 发送 WebRTC offer
- 建连成功后，视频通过 WebRTC 媒体轨道下发

### Curl 示例

```bash
curl -X POST "http://<host>:9011/offer" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "offer",
    "sdp": "v=0..."
  }'
```

## `[POST] http://<host>:9012/offer`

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
| `type` | 是 | string | - | 固定传 `offer` |
| `sdp` | 是 | string | - | 浏览器本地 `RTCPeerConnection` 生成的 SDP offer |

### 请求示例

```json
{
  "type": "offer",
  "sdp": "v=0..."
}
```

### 成功响应

- HTTP `200`

```json
{
  "type": "answer",
  "sdp": "v=0..."
}
```

### 错误响应

- HTTP `4xx/5xx`：SDP 不合法或信令服务不可用

### 说明

- 当前前端云台红外画面直接向 `:9012` 发送 WebRTC offer
- 建连成功后，视频通过 WebRTC 媒体轨道下发

### Curl 示例

```bash
curl -X POST "http://<host>:9012/offer" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "offer",
    "sdp": "v=0..."
  }'
```

## `[POST] http://<host>:9010/offer`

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
| `type` | 是 | string | - | 固定传 `offer` |
| `sdp` | 是 | string | - | 浏览器本地 `RTCPeerConnection` 生成的 SDP offer |

### 请求示例

```json
{
  "type": "offer",
  "sdp": "v=0..."
}
```

### 成功响应

- HTTP `200`

```json
{
  "type": "answer",
  "sdp": "v=0..."
}
```

### 错误响应

- HTTP `4xx/5xx`：SDP 不合法或信令服务不可用

### 说明

- 当前前端实时点云预览直接向 `:9010` 发送 WebRTC offer
- 建连成功后，点云和位姿数据通过 WebRTC DataChannel 下发

### Curl 示例

```bash
curl -X POST "http://<host>:9010/offer" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "offer",
    "sdp": "v=0..."
  }'
```

## `[POST] http://<host>:9013/offer`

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
| `type` | 是 | string | - | 固定传 `offer` |
| `sdp` | 是 | string | - | 浏览器本地 `RTCPeerConnection` 生成的 SDP offer |

### 请求示例

```json
{
  "type": "offer",
  "sdp": "v=0..."
}
```

### 成功响应

- HTTP `200`

```json
{
  "type": "answer",
  "sdp": "v=0..."
}
```

### 错误响应

- HTTP `4xx/5xx`：SDP 不合法或信令服务不可用

### 说明

- 当前前端路径预览直接向 `:9013` 发送 WebRTC offer
- 建连成功后，路径数据通过 WebRTC DataChannel 下发

### Curl 示例

```bash
curl -X POST "http://<host>:9013/offer" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "offer",
    "sdp": "v=0..."
  }'
```
