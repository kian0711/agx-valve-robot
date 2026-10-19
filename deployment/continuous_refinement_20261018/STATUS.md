# 连续末端控制优化状态（2026-10-18）

目标：沿用用户更早版本的 20 ms Servo 速度下发方法，修正今日新增逻辑造成的中断，不整包回滚相机、照片、导航和工作台。

已核对：
- 远端 `/home/dog/home_loc_stage_20261012/valve_detector/continuous_jog.py` 是 2026-10-08 留存的连续 Servo 实现。
- 新版额外添加了：初始位置/对齐检查、停止核验、TCP 偏移保护、基于按下起点累计位移的提前 1° 停止。
- 最近 Z+ 按键操作的真实日志在约 0.329 秒被 joint4 提前限位停止打断；不能将它归因为按键界面刷新。
- 最新已读取状态中 execution_ready 与 jog_ready 均为 true，关节已回到有效范围；不应继续引用此前 J2/J7 超限快照作为当前原因。

本目录候选修改：
- continuous_speed.py：按 Servo 关节速度方向计算统一减速系数；向内运动不因附近边界减速；保留真实限位拒绝与边界停止。
- patch.py：保留 20 ms 连续发送；替换按下起点累计位移触发的提前停止；速度逐步增加/改变。
- test_refinement.py：使用真实 ROS 消息类型与假的发布器验证六轴各连续 50 周期、渐变、方向和限位处理。已经通过。
- probe_axes.py：创建独立 `codex_axis_probe` Servo 节点；唯一轨迹输出 `/codex_axis_probe/trajectory`；不发布驱动开门或硬件运动命令。

未部署：
- 候选控制修改尚未覆盖正式服务。
- 独立 Servo 验证未得到有效方向结果。第一次 start_servo 回调等待超时，随后结束节点时生成 RCLError 日志；已向首次节点 PID 6162 发 KILL 清理。
- 第二次验证扩大初始化等待后，SSH 被远端断开、HTTP 状态接口也超时。第二个验证进程可能仍在运行；远端资源压力是推测，尚未核实。
- 需恢复访问后优先清理仅属于 codex_axis_probe 的测试节点和 `/tmp/probe_axes.py`，检查内存/日志，再核对源文件摘要，禁止直接部署过期候选。

验收边界：模拟连续发送通过不能代表真实机械臂已经平滑跟随；尚未进行真实运动验收。

后续进展：Jetson 重启后 SSH 恢复，独立验证节点不存在。2026-10-18 22:43 起已部署 continuous_jog.py 与 continuous_speed.py；保留原 20ms Servo 方法，改为方向减速和速度渐变。17 项相关回归通过；修正旧恢复失败标记锁住当前就绪状态的问题。最新 execution_ready=true、jog_ready=true、enabled_result=true、反馈新鲜、NRestarts=0。真实手感等待现场短按验证。

23:15 后续修正已部署：依据实际 Servo 位置目标而非仅速度字段判定接近限位方向；启动前暂停并用零指令刷新滤波状态，非阻塞等待 100ms 后恢复；驱动 Servo 目标限位采用 SDK/URDF 交集并保留 .002rad 余量。已回放确认原 SDK-only guard 接受的故障目标被拒绝。33 项相关测试通过。最新实测使能、直接控制、执行就绪均为 true，反馈新鲜，Web/驱动 NRestarts=0；真实流畅性仍待新版操作记录验证。
