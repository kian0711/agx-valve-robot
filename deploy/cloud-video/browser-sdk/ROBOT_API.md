# 多机器狗前端 HTTP / WebSocket 接入

服务器：`https://market.safeprohrs.com`。首台设备 ID：`dog-001`。
每台狗独立 ID、SSH 账号/密钥、服务器回环端口、只读与控制 API 密钥。
传输链路：底盘二开容器 → 主动 SSH 隧道 → 服务器 Nginx → HTTPS/WSS 前端。
Jetson 仅作源码维护入口，不参与运行时转发。公网接口不提供 ROS 任意发布或任意 URL 代理。

## 地址与权限

设备列表（ID、名称与 capabilities，无密钥）：
`GET https://market.safeprohrs.com/robot-api/devices`

设备接口前缀：
`https://market.safeprohrs.com/robot-api/dogs/{device_id}`

| 方法 | 相对路径 | 用途 | 权限 |
|---|---|---|---|
| GET | /health | 支持 health 的设备可查询分项状态 | 专属只读密钥 |
| GET | /capabilities | 本设备支持的接口 | 只读 |
| GET | /maps | 已保存地图列表 | 只读 |
| GET | /pointcloud?max_points=5000 | 当前实时点云，JSON XYZ | 只读 |
| GET | /maps/{map_id}/pointcloud | 保存地图点云，原始文件响应 | 只读 |
| GET | /tasks | 任务列表，可传 map_id | 只读 |
| GET | /tasks/{task_id} | 任务详情和原厂程序 | 只读 |
| GET | /tasks/runs/current | 当前运行，可能为 null | 只读 |
| GET | /tasks/runs/{run_id} | 运行详情 | 只读 |
| POST | /tasks | 创建任务定义 | 控制 |
| PUT | /tasks/{task_id}/program | 设置原厂任务程序 | 控制 |
| POST | /tasks/{task_id}/run | 下发执行已有任务 | 控制 |
| POST | /tasks/{task_id}/cancel | 取消任务 | 控制 |
| POST | /tasks/runs/{run_id}/pause | 暂停整个任务运行 | 控制 |
| POST | /tasks/runs/{run_id}/resume | 恢复任务运行 | 控制 |
| WSS | /ws/telemetry | 电量、姿态位置、TF、GNSS，约 2 Hz | 只读 |
| WSS | /ws/video | 连续二进制 JPEG 帧 | 只读 |

只读和控制密钥按设备独立分发，不使用底盘账号密码登录公网接口。
HTTP 使用 `Authorization: Bearer <密钥>`。不把密钥放 URL、Git、公共示例或公开静态页面。
控制密钥建议由业务后端保管，再向授权用户提供受控调用；如由浏览器使用，应在登录授权后运行时注入。
CORS 支持跨域 Authorization 请求，不使用跨域 Cookie。现有匿名 MJPEG 视频入口继续保留。

所有写接口都需要 `Idempotency-Key`，字符为字母、数字、下划线或连字符，长度 8–80。
每次用户操作生成一个新 ID；同一操作的重试复用同一个 ID，不能改请求内容。
记录保存 24 小时并跨视频服务重启保留。同 ID 不同内容返回 409。
不自动重试控制指令。若返回 `outcome_unknown`，先查询当前运行，不要换 ID 再下发。

## HTTP 示例

```js
const origin = "https://market.safeprohrs.com";
const dogId = "dog-001"; // 换狗时同时换为该狗的密钥
const base = `${origin}/robot-api/dogs/${dogId}`;
const readToken = getAuthorizedReadToken(); // 由业务系统提供

async function get(path) {
  const response = await fetch(base + path, {
    headers: { Authorization: `Bearer ${readToken}` },
    credentials: "omit"
  });
  const body = await response.json();
  if (!response.ok) throw Object.assign(new Error("HTTP " + response.status), { body });
  return body;
}

const tasks = await get("/tasks");
const running = await get("/tasks/runs/current");
const cloud = await get("/pointcloud?max_points=5000");
// cloud.data.points: [[x,y,z], ...]
// cloud.data.frame_id / stamp: 原 ROS 坐标系和源时间，不自动转换坐标系。
```

JSON 成功响应：
```json
{
  "device_id": "dog-001",
  "received_at": 1796700000.0,
  "data": {}
}
```

任务和地图列表的 `data` 保留原厂响应结构，例如 `data.code`、`data.msg`、`data.data.tasks`。
创建/执行权限、任务有效性及安全状态继续由原厂服务校验，接入层不绕过。
任务程序使用原厂 Blockly/SDK 的 `program` 结构，此接口不做程序格式转换。

下发示例（会引起机器人动作，只在获得操作授权后调用）：

```js
import { RobotClient } from "./robot-client.mjs";

const api = new RobotClient({
  deviceId: "dog-001",
  readToken: getAuthorizedReadToken(),
  controlToken: getAuthorizedControlToken()
});

// 用户确认执行后调用；点击后禁用按钮，避免生成两个不同请求 ID。
const requestId = crypto.randomUUID();
const result = await api.runTask(selectedTaskId, requestId);

// 暂停/恢复必须使用运行 ID run_id，不是任务 ID task_id。
const current = await api.currentRun();
const runId = current.data.data?.run_id;
if (runId) {
  // 按用户操作单独调用，不要把这几行当成自动执行序列。
  // await api.pauseRun(runId, crypto.randomUUID());
  // await api.resumeRun(runId, crypto.randomUUID());
}
// await api.cancelTask(selectedTaskId, crypto.randomUUID());
```

## WebSocket 遥测示例

URL：
`wss://market.safeprohrs.com/robot-api/dogs/dog-001/ws/telemetry`

连接建立后 5 秒内发送认证帧。密钥不能写在 URL 查询参数。
WebSocket 只收数据；认证后发送控制消息会关闭连接，任务指令必须走 HTTP。

```js
const ws = new WebSocket(
  "wss://market.safeprohrs.com/robot-api/dogs/dog-001/ws/telemetry"
);
ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: readToken }));
ws.onmessage = ({ data }) => {
  const message = JSON.parse(data);
  if (message.type === "ready") return;
  if (message.type !== "telemetry") return;
  if (message.device_id !== dogId) throw new Error("设备 ID 不匹配");

  const { battery, pose, transforms, gnss } = message.channels;
  // bms_soc 的 data.data 是百分比值，例如 27 表示 27%，不需要再乘 100。
  console.log("电量", battery.available ? battery.data.data : null);
  console.log("位置/姿态", pose.available ? pose.data : null);
  console.log("TF", transforms.available ? transforms.data : null);
};
window.addEventListener("pagehide", () => ws.close());
```

遥测结构：
```json
{
  "type": "telemetry",
  "device_id": "dog-001",
  "sequence": 1,
  "timestamp": 1796700000.0,
  "channels": {
    "battery": { "available": true, "age_s": 0.2, "data": { "data": 27 } },
    "charging": { "available": false, "age_s": null, "data": null },
    "pose": { "available": false, "age_s": null, "data": null },
    "transforms": { "available": false, "age_s": null, "data": null },
    "gnss": { "available": false, "age_s": null, "data": null }
  }
}
```

各通道独立判断新鲜度；超过 3 秒不再输出该通道旧值。
`timestamp` 是二开空间发送时间，`age_s` 是接入层收到上游消息后的时间差，不等于传感器绝对采样年龄。
dog-001 在底盘二开空间内直接调用原厂 SDK，先读 `status_current_pose()`，缺少有效坐标时再读 `nav_current_position()`。定位状态由 `nav_state()` 提供。设备通过自身隧道上报，运行时无需连接 Jetson。`transforms` 保留 ROS TF 的 frame_id、child_frame_id、translation、rotation 四元数。
定位或传感器未运行时可能没有 pose/TF/点云；不填零、不重放旧图、不自动启动导航或建图。
前端应显示“数据不可用”，不要把 null 当成机器人位于原点。

## WebSocket 视频示例

URL：
`wss://market.safeprohrs.com/robot-api/dogs/dog-001/ws/video`

认证成功先返回 JSON `ready`，之后每条二进制消息是一张完整 JPEG。
WebSocket 数据不能直接写入 img.src 或 video.src，需要生成 Blob URL。

```html
<img id="robotVideo" alt="机器狗视频" style="max-width:640px;width:100%">
<script type="module">
  import { RobotClient } from "./robot-client.mjs";
  const api = new RobotClient({
    deviceId: "dog-001",
    readToken: getAuthorizedReadToken()
  });
  const stopVideo = api.watchVideo(document.querySelector("#robotVideo"), {
    onState: state => console.log("视频状态", state)
  });
  const stopTelemetry = api.watchTelemetry(data => console.log(data));
  window.addEventListener("pagehide", () => {
    stopVideo();
    stopTelemetry();
  });
</script>
```

SDK 对只读 WebSocket 自动退避重连；认证失败不重连。页面离开或组件卸载时必须调用 stop。
正常源使用 WebRTC 取图，必要时降级为底盘新 JPEG 快照，公网输出仍为 JPEG 帧。
当前视频最多 4 个同时读者（MJPEG、截图和 WS 共用），每台狗最多 12 个已接入 API WebSocket。
慢视频连接停止发送并关闭，不无限缓存帧。旧入口 `/robot-video/` 不变。

## 点云

实时：`GET /pointcloud?max_points=5000`，最大 20000 点，均匀抽样、过滤非有限坐标，最多 2 个并发快照。
默认源 `/livox/lidar`。如设备实际用另一话题，在私有配置 `pointcloud_topic` 中明确设置。
没有新消息返回 503 `pointcloud_unavailable`。不会自动开启激光雷达、SLAM 或导航。
保存地图：先 GET /maps 获取 map_id，再 GET /maps/{map_id}/pointcloud；返回原厂文件，不保证与实时 JSON 同格式，按 Content-Type/PCD 文件头解析。

## 错误和权限

- 401：设备密钥缺失或错误；只读密钥不能控制任务。
- 404：设备 ID 或接口不存在。换设备必须使用新设备独立密钥。
- 409：幂等冲突或原厂拒绝当前任务操作。
- 429：点云请求并发达到上限。
- 502：设备隧道/上游不可用，或任务结果不明确。
- 503：点云、定位等源未就绪，或原厂读取失败。
- WS 4401：认证失败；4400：发送了非认证数据；4429：连接数超过限制。

## 运维与扩展

唯一源码入口：/home/dog/agx_arm，维护遵循 PROJECT_ENTRY.md、AGENTS.md 和总入口写锁。
新增设备在私有 fleet-registry.json 注册独立 id/remote_port/name，配置该狗独立 SSH 账号和受限回环转发权限。
底盘 config.json 增加 device_id、api_read_key、api_control_key、nav_credentials_file、action_store。
把 tools/robot_gateway.py 与 cloud_gimbal_video.py 同步至该狗安装端，再生成并安装 Nginx 路由。
模板支持多狗，但没有注册、安装和验证的设备不能宣称在线。不要复制 dog-001 的控制密钥给另一台狗。
当前容器启动方式仍需由容器管理端配置 container-entrypoint.sh；本次未重启容器验证开机自启。

本次验证不执行真实任务。任务写接口通过模拟底盘测试验证路由、鉴权、去重与错误处理，真实任务执行/暂停/取消需现场受控验收。

### 位姿通道与坐标系（实时接入修复）

- `channels.pose` 按 `map_pose`、`local_pose`、`sdk_pose` 的顺序选取新鲜位姿。没有对应场地地图也可展示机身坐标。仅有里程时，位姿的 `available` 为 false。
- `channels.local_pose` 读取 `odom → base_link`，保留四元数和源时间戳。可在私有配置中设置 `pose_child_frame`。
- `channels.sdk_pose` 提供尚未确认地图定位的 SDK 坐标，`frame_id` 可能为 `unknown`。坐标单位为米，角度统一为弧度。缺少的高度或姿态角留空。
- `channels.map_pose` 仅在定位就绪且坐标与当前地图匹配时提供。切换地图时应先隐藏原有标记。
- `channels.mileage` 独立提供 `boot_distance_m`、`system_distance_m`、`distance_traveled_m` 和 `navigation_distance_m` 中可用的字段，单位为米。
- `channels.localization`：提供选中 map_id、phase、ready 与原厂定位状态/错误。
- 局部位姿带 `frame_id: "odom"`、`map_localized: false`，不得直接画成地图 20 上的绝对坐标。地图定位成功后 pose 会优先使用地图位姿。
- 不用 IMU 或雷达安装点的坐标冒充机身坐标；重复或倒退的 TF 时间戳不会刷新机身位姿的新鲜度。
- 实时点云的 `frame_id` 仍由源决定（当前为 `laser_link`），前端叠加到地图前需要相应坐标变换，不可把雷达局部点直接当地图点。

```js
api.watchTelemetry(({ channels }) => {
  const pose = channels.pose;
  showLocalization(channels.localization?.data ?? null);
  showMileage(channels.mileage?.available ? channels.mileage.data : null);
  if (!pose.available) {
    clearMapRobot();
    return showPoseUnavailable();
  }
  const p = pose.data;
  showPosition(p.x, p.y, p.z);
  showAttitude(p.roll, p.pitch, p.yaw); // 局部位姿的角度单位为 rad
  showCoordinateFrame(p.frame_id);
  if (p.map_localized && p.frame_id === 'map' && channels.localization?.data?.ready &&
      p.map_id != null && String(p.map_id) === String(selectedMapId) &&
      String(channels.localization.data.map_id) === String(selectedMapId)) {
    updateMapRobot(p);
  } else {
    clearMapRobot(); // 仍可展示实时局部位置和姿态，地图定位状态单独显示
  }
});
```

### 无现场地图时的只读接入

用 `await api.maps()` 列出已建地图。用 `await api.mapPointcloud(mapId, {signal, maxBytes: 50 * 1024 * 1024})` 下载 PCD，结果为 Blob。取消下载可调用对应的 AbortController。超出预览上限时抛出 RangeError。预览不会切换底盘定位地图，也不要求在线位姿。

通过 `api.watchTelemetry(callback)` 独立订阅状态和位姿。没有现场地图时仍可查看历史地图和里程。收到有效局部坐标后直接显示，待以后启用对应场地地图并完成定位后再叠加标记。

## 服务器查看界面

入口：https://market.safeprohrs.com/robot-video/ 。选择机器狗，输入该狗只读密钥或导入含 device_id、read_token 的 JSON 接入文件，再点击连接设备。页面提供电量、视频、雷达点云俯视/侧视投影、机身位姿及任务列表和当前运行，仅执行只读请求。密钥只保留于当前页面内存，换狗、刷新或关闭后需重新输入。

点云显示原始雷达坐标，不自动叠加地图；位姿明确区分 odom 局部坐标与地图坐标。现场已确认不在地图 20 的场地，因此需要正确场地地图才能完成地图定位。


## dog-001 手动控制扩展

服务器查看页新增 dog-001 独立控制区，需另行导入控制密钥。支持站起、坐下、按住方向移动和停止；复用现有机械臂/急停/导航互锁。dog-002 不启用此扩展。API、运行依赖及验收边界见 [dog-001 控制说明](../CONTROL_DOG_001.md)。

## 已建地图预览

查看页连接设备后会读取地图列表。选择地图并点击“加载并查看”，仅通过 GET /maps/{map_id}/pointcloud 下载已保存地图，不调用导航或定位启动接口。预览支持 binary / ascii PCD 的 XYZ 坐标、俯视和侧视、缩放、拖动平移及适应窗口；最多下载 50 MB、抽样显示 100,000 点。不支持的格式显示明确错误，不作为空地图处理。

换狗或断开连接会取消地图请求并清空地图。当前预览不将局部位姿或雷达实时点叠加到已建地图。

已建地图默认提供三维正交视图，基于原始 XYZ 点云旋转观察，并按深度排序绘制。拖动旋转，右键或“拖动方式 → 平移”进行平移；滚轮或按钮缩放，“适应窗口”复位相机。保留 XY 俯视与 XZ 侧视、XYZ 方向指示。不将此视图作为定位或导航控制。

### 地图内机器人位置与朝向

查看页只读取遥测 map_pose（或已定位的 pose）和 localization，在 ready=true、定位 map_id 与所看地图相同、位姿 frame_id=map 且 map_localized=true 时叠加位置。位姿自带 map_id 时也必须匹配。各通道须提供新鲜 age_s，断线、过期或切换设备后隐藏标记；odom 局部位姿不叠加。

青色圆点标记 XYZ 位置，箭头表示机身前向。朝向支持 orientation/quaternion 的 x/y/z/w 四元数，或明确带 yaw_unit/angle_unit（rad/radian/radians 或 deg/degree/degrees）的 yaw。不猜测未标单位的角度；仅位置有效时显示圆点并提示朝向不可用。标记位于当前视野外时提示平移或缩小查看。

本功能不启动定位、导航或运动。当前 dog-001 尚未定位，因此实机应显示不可用；标记显示与失效逻辑通过浏览器内模拟数据验证，不代表实机地图定位验收完成。


## 多前端接入与运行状态

浏览器可直接导入服务器发布的同一份模块。通过业务系统在运行时提供所选设备的只读密钥。

```js
import {RobotClient} from "https://market.safeprohrs.com/robot-video/robot-client.mjs";
const devices = await RobotClient.devices();
const selected = devices.find(device => device.id === "dog-001");
if (!selected) throw new Error("未登记设备");
const api = new RobotClient({deviceId: selected.id, readToken: getAuthorizedReadToken()});
if (selected.capabilities?.health) {
  const report = await api.health(AbortSignal.timeout(10000));
  console.log(report.status, report.services, report.observed_at);
}
```

- 服务状态由云端独立读取，最多缓存 10 秒。observed_at 为 Unix 秒。接口 200 表示查询成功，需继续读取 status（ok、degraded、offline）。
- video 为 idle 表示按需取流正在待机。telemetry 用新鲜电量消息检查数据源，不代表定位成功。navigation 通过只读当前运行接口确认服务可用。control 只表示安全服务连接状态，不能作为运动许可。
- pointcloud 为 no_publisher 时已确认原厂无点云发布者。unavailable 表示没有有效数据。页面须保留未知状态，不能拿保存地图替代实时点云。
- 设备切换前关闭旧 WebSocket 和轮询，丢弃旧密钥。chassis_control 只用于显示入口，操作仍须独立授权。设备列表接口不返回密钥。只读页面不需要控制密钥。
