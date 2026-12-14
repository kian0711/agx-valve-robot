# Web v1 只读展示组件（离线，未装配）

仅供宿主在登录后显式装配。导入模块没有网络副作用。在专用空元素中以纯文本输出机械臂模式、TCP 毫米坐标、夹爪毫米开度和各任务的阶段。不得将文本或状态用于授权、安全判断、确认停稳或推进任务。

```js
import {mountDisplay} from './static/display_panel_v1.mjs';
const panel = mountDisplay(outputElement, {
  authenticate: ({signal}) => host.checkCurrentLogin({signal}),
  taskIds: ['A', 'B']
});
// 宿主在会话撤销时调用 panel.revoke()，组件拆除时调用 panel.unmount()。
```

- 宿主提供可中止、不续期的登录检查，只有严格返回 true 才继续。失效返回 false 或抛出含 status 401/403 的错误。宿主必须独立鉴权、检查 Origin 和审计每个请求。退出后重新登录或更换关注任务须拆除旧组件并重新装配。支持 0–8 个显式任务 ID。完整模式未指定 ID 时不展示任务。仅任务模式未指定 ID 时自动跟随最新任务。
- 每次进入先验证登录，再以同源 GET 读取 /api/v1/config，要求版本 1.0.0 和固定 /ws/v1/state。仅当 modules 严格为 ["task"] 时只订阅 task 且不渲染机械臂、TCP 或夹爪。完整模式仍须同时具有 arm、gripper、task 权限。其他不完整组合拒绝连接。连接只发送一次 subscribe。隐藏、pagehide、卸载、断开立即清空显示并取消查询。普通网络失败最多连续重试五次（250/500/1000/2000/4000 ms），收到有效快照才重置。握手总预算 5 秒，单次 GET 3 秒。401/403、4401/4403、协议拒绝、撤销和版本不兼容后不自动恢复。
- 自动摘要只保留 dog_ops 当前实例中最新一条任务的 ID 和阶段。空闲无记录、无效、过期和断线显示未知。取消未证实、删除及事件缺口标注原因。缺口期间不沿用旧结果，同批事件只补查最后的 ID。该条补查还须和全局最新行在 ID、实例、序号、观测时间与状态上一致，跨任务或迟到的结果不得恢复摘要。补查失败等待下一条可信事件，不轮询。
- 使用 StateClient/StateStore 过滤旧实例与旧序号。dog_ops 的事件序号跨任务共享。首次快照缺少的关注任务、全局缺口涉及的全部关注任务，分别 GET /api/v1/state?modules=task&task_id=... 。只接受匹配 ID、实例及序号的 task，显式关注任务时 items 只校验补查覆盖范围。失败保持未知，等待新事件或下次进入，不循环轮询。Arm 事件不在此组件展示。
- 展示过期预算为 arm/state 200 ms、arm/feedback 与 gripper/state 800 ms、task/state 5000 ms。仅为本组件策略。要求可信来源、非零观测时间、有效标记，按服务端 age_ms 加浏览器单调经过时间过期。补查额外计入完整请求等待。同一实例的同次观测以最早的有效采样时刻累计年龄，状态字段变化、补查和重连均不重置时效。不同任务 ID 单独计时，自动摘要切换任务不会借用别的任务年龄。WS 不具备跨机时钟同步，不能直接测出单程网络等待。数据变化合并至下一动画帧，静默时只为最近过期时间设定时器，文本不变不写 DOM。
- 在总入口写锁内从本包执行 `node --test test/test_display_panel_v1.mjs`。Python 进程内使用 Arm Replay/display_records、TaskState 和真实 StateAdapter、DisplayTransport 生成包，Node 注入同源传输、虚拟时钟、动画帧及文本元素。模拟 20 Hz 数据源、12–36 ms 传输等待、60 Hz 绘制，统计源到文本写入的时间和次数，不含真实浏览器布局、设备、网络或服务时延。
