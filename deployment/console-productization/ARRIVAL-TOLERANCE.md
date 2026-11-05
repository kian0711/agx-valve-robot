# 工作点到达容差

每个工作点可填 distance_tolerance（米）和 angle_tolerance（度），留空不覆盖底盘设置。值必须有限且大于零，应用上限为位置 10 米、朝向 180 度。配置保存、任务快照、草稿恢复和配置导出均保留字段。旧配置继续原有行为。

首点、下一点、收臂后导航与队列下一任务都传递本点参数到 nav_goto_waypoint。角度原值传递不转换为弧度。网页自动到点复核以及姿态切换后的定位恢复使用自定义距离容差；角度由底盘判断，本次到点回执与新鲜定位要求保留。

单位依据：2026-11-05 实机 FISHNAVSYS 页面 assets/index-5e1f908c.js 明确标注“距离容差 (米)”和“角度容差 (度)”，绑定值直接写入 distance_tolerance / angle_tolerance；SDK client.py 通过 extra 原值传递到 /nav/goto_waypoint。未执行真实导航来试探参数。

验证：92 项 Python 隔离回归测试，13 项前端检查通过。
