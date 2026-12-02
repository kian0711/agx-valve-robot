# 浏览器云台视频 SDK

纯 JavaScript ES 模块，无 npm 依赖，不依赖 Python、Jetson 或摄像头权限。
唯一源码：/home/dog/agx_arm/deploy/cloud-video/browser-sdk。下载到其他电脑仅作消费使用，不创建另一研发入口。

## 运行示例

将本目录作为静态文件部署到你的前端开发服务器，打开 example.html，点击“连接视频”。
不要通过 file:// 直接打开。接收视频的电脑必须能访问底盘及 SDP 中协商的媒体地址。
可见光默认 POST http://192.168.123.100:9011/offer；红外为 9012/offer。
底盘两个端口的 OPTIONS 预检已实测允许 Origin *、POST 和 content-type。
实际 POST 响应的 CORS、浏览器本地网络权限和编解码兼容性仍须现场验证。

## 前端调用

```javascript
import { GimbalVideoClient } from './gimbal-video.mjs';
const client = new GimbalVideoClient({
  host: '192.168.123.100',
  stream: 'raw', // ir 为红外
  onState: ({ state, detail }) => console.log(state, detail),
});
await client.connect(document.querySelector('video')); // 收到可播放帧才完成
// 页面卸载或切换设备前：
client.stop();
```

Vue 在 onBeforeUnmount、React 在 effect cleanup 调用 stop()。
connect() 会取消上次连接，旧请求不会覆盖新连接。
onState 通知 connecting / playing / disconnected / error / stopped；异常有 code 和 message。
默认连接与首帧总超时 40 秒，可通过 timeoutMs 配置。
stop() 会取消请求、关闭 RTCPeerConnection 并清空本 SDK 设置的视频。
收到 disconnected 通知时可等网络恢复；failed 会关闭连接，需要再次 connect()。
不自动无限重连，不发送任何云台或机器人运动指令。
getStats() 返回原生 RTCStatsReport，供调用方查看帧率、丢包等。

## 网络与协议边界

- SDP 请求、响应格式为 {sdp, type}；使用 recvonly，等待 ICE 收集完成后一次性发送。
- offerUrl 可覆盖默认地址，用于同源 HTTPS 协商代理；代理仅解决协商 HTTP，不能代替媒体路由。
- HTTPS 页面请求底盘 HTTP 可能被混合内容或本地网络策略拦截。应由现场部署环境提供合适的同源/HTTPS 接入，不关闭浏览器安全设置。
- iceServers 可传递已有 STUN/TURN 配置；公网可用性仍取决于底盘和浏览器双方的候选地址与网络。单独填写 TURN 不保证厂家底盘兼容。
- 此 SDK 是浏览器与底盘直连；现有公网 MJPEG 页面继续使用原链路，不会因增加 SDK 自动去掉 Jetson。
- 本示例不包含 Python 中的抓图降级和 aiortc 专用 DTLS 补丁；浏览器自行实现 WebRTC/DTLS，需实机验证兼容性。
- playing 表示已建立媒体连接并得到可播放帧，不代表后续每一时刻都有新帧；需要持续质量监控时读取 getStats()。

## 验证

```bash
node --check gimbal-video.mjs
node --test gimbal-video.test.mjs
```

自动测试使用浏览器 API 替身，验证协议、取消、超时、连接故障、首帧与清理行为，不能代替浏览器实机取流测试。
参考：[RTCPeerConnection](https://developer.mozilla.org/en-US/docs/Web/API/RTCPeerConnection)、[CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)。
