# 整个机器人项目的统一研发规则（用户明确要求）

适用 AGX、Nero、夹爪、G11 遥控器、机器人网页、消防定位、地图、底盘安全与视频等整个机器人项目；不限制无关项目。
唯一总入口是 Jetson `dog@192.168.31.51:/home/dog/agx_arm`。任何 Codex 会话开始修改前必须读该目录 `PROJECT_ENTRY.md`、`AGENTS.md`，按清单定位在用源码。
本机入口命令：`python3 /home/kian/hrs/project.py status`；写操作用 `project.py --reason "任务" run -- <命令>`，G11 本机模块加 `--target g11`（参数放在 run 前）。
Jetson 上用 `python3 /home/dog/agx_arm/tools/project_entry.py --reason "任务" run -- <命令>`。
所有编辑、构建、安装、服务重启和 Git 提交/推送须在同一总入口写锁期间完成；只读检查可不加锁。不得后台化写进程。锁被占用时等待，不得删锁或绕过 hook。
禁止创建日期版本、额外研发 clone/worktree、从旧目录部署；G11 安装端不是研发源。保留已存在的未提交修改和历史恢复资料。不得自动执行机械臂/底盘运动来验证入口。
其他组件路径以 PROJECT_ENTRY.md 为准；不得因旧规则只写“机械臂”而将网页、消防或遥控器排除在入口管理之外。
这些规则用于正常研发协作，并非 root/同账号无法绕过的安全隔离。已有会话下一次写入前应重新读取。
