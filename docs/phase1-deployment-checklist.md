# Phase 1 部署与验收清单（未执行）

目标：dog@192.168.10.45 / nvidia。候选 productize，运行 main 保持基线。
本清单在 Phase 9 收尾核对时更新；Phase 1 历史结果保留在 phase1-20261019.md。
本清单仅供审阅；不是部署、覆盖 install、重启、运动、合并或推送许可。

## 1. 当前门禁

- [x] Phase 0.5 / Phase 1 条件审查修复及临时端口单测。
- [x] 三包仅 /tmp 隔离构建；新增测试通过。
- [x] Phase 9 已修复原有 4 个功能测试夹具和 2 个规范测试；两个模式均全量通过（保留上游 1 项版权检查跳过）。
- [ ] GitHub 托管/ros:humble 容器 CI 实际运行尚未完成；本机双模式通过不代替容器验证。
- [x] 保留 installed 包现有的底盘 limit_guard 调用与绑定，补纯逻辑测试。
- [x] systemd 249 user 单元 LoadCredential 用假数据验证成功。
- [ ] 真实凭据迁移、token 提供、mode 首次初始化和候选进程激活未执行。
- [ ] 用户双模式真机验证未执行，没有 phase-1-verified tag。

部署前再次读取两处 git status；发现用户现场改动先保留并对齐，不覆盖。
确认候选提交及依赖一致，保存旧源码/正式 install/相关 unit/drop-in 的清单和 SHA-256。
归档只能复制或移动，不能删除备份；回滚路径必须先确认可用。

## 2. 后续部署窗口：由用户逐项授权并执行

1. 确认无点动、阀门 workflow、dog_ops、队列、底盘方向控制或回位执行。
   人员与运动区域核对、实体急停可用。不能只因页面无操作就推断没有后台任务。
2. 先确定候选安装前缀与每个服务的激活方式。可采用隔离候选前缀，保持 main 与正式 install 不变；
   /tmp/agx_phase1_review_install 目前仅是测试产物，不是持久部署位置。
   本轮只允许 /tmp 构建，持久前缀/正式 install 的写入需另行明确批准。
3. 展示并审核所有拟改 unit/drop-in/wrapper 差异；原 Restart 策略保持。
   driver 必须保留等待 nero-initial-position 退出与 can0 UP 的原循环，不能用裸 launch 跳过。
   HM 的 8094 仍只本机。不要把 Web 候选激活误认为其他节点也已更新。
4. 首次 mode.yaml 仍按用户决定由未来部署脚本创建 production，0600、运行用户属主。
   Phase 2 后 install.sh --install 转交 install_files.py：先检查候选安装前缀，再复制 deploy 文件/user unit，
   备份被覆盖文件，缺失时创建 production mode 和 token；已有私密配置不覆盖。
   --init-web-token 仍是单独的 token 初始化入口。本轮两种安装入口均未对实机执行。
   模式说明与切换步骤见 modes.md；文件安装不等于服务已激活。
5. 用户手工生成 token（本轮没有执行）：

       cd /home/dog/agx_arm_ws_productize
       bash deploy/install.sh --init-web-token

   secrets.token_urlsafe(32)，新文件 ~/.config/agx-studio/web-token 为 0600；已有路径不覆盖。
   不把 token 放到命令行、工单、聊天或审计日志。初始化命令不打印 token 值。
6. 按 security.md 在仓库外准备 0600 的 systemd 凭据源；真实 LoadCredential 激活仍需验收。
   CREDENTIALS_DIRECTORY 存在但无效时禁止静默退回旧凭据。
   boot-home.json 本轮保持原状，迁移由用户后续单独执行。
7. 同步候选回位客户端与 Web 版本；return_initial_pose.py 已要求 token，旧脚本访问新 API 会 401。
   不为验证认证而执行回位脚本，连默认“仅规划”也会构造 ROS 节点，不能由 Codex自行运行。
8. Web 启动会创建 WebArm 并关联 CAN 控制，按运动关联服务处理。
   agx-web、driver、planning、servo、hm-motor 等具体重启操作均需用户当次批准；
   本清单不执行 daemon-reload、enable/disable 或任何重启。

## 3. production 的访问前置条件

本地端口必须与设备端口相同：

    ssh -L 8082:127.0.0.1:8082 -L 8083:127.0.0.1:8083 dog@192.168.10.45

打开 http://localhost:8082 或 http://127.0.0.1:8082 。
不能换成 -L 18082:127.0.0.1:8082：Origin 变为 localhost:18082，会被 production 拒绝。
8083 的本地端口也必须保持，页面按服务器配置连接该端口。
本地端口占用时先安排释放端口或换机器，不用改端口来绕过白名单。

## 4. 两种模式的用户验收矩阵

| 检查项 | production | debug |
| --- | --- | --- |
| HTTP/WS 监听 | 127.0.0.1；走双隧道 | mode.yaml 指定地址与显式 Origin |
| 缺/错 token | API 401，不转发控制 | 相同 |
| 登录失败限流 | 5 次/60 秒后 429；审计不含 token | 相同 |
| Cookie | 成功认证滑动续期；空闲 8h/绝对 24h | 相同 |
| 到期提醒 | 前 5 分钟提示重新登录 | 相同 |
| 停止请求 401 | 醒目“停止未生效，请使用实体急停” | 相同 |
| 诊断 API | 404 | 正确认证后只读；非法 unit 400 |
| Wi-Fi scan/connect | 404 | 认证后允许，切网测试另行安排 |
| 模式横幅 | 无 | 四类页面固定红色横幅 |
| 浏览器底盘登录 | localStorage 仅 username，后端保持会话 | 相同 |
| HM 页面 | Web 代理需认证；底层 8094 本机 | 相同 |
| 点动松手/断网 | 用户真机确认停止；看门狗与限位保持 | 相同 |

移动与网络中断测试必须由用户在受控现场执行，不由 Codex 发 CAN、调用运动 API 或启动节点。
会话/限流测试优先用假对象和临时端口；不得拿正在运动的设备强行制造过期状态。

## 5. 失败与回滚

任一停止响应不确定时先按实体急停、停止验收，保留日志；不能用取消认证来恢复可用性。
回滚使用部署前保存的源码/安装前缀/unit/drop-in 清单；不删除旧文件或备份。
恢复进程同样涉及运动关联服务，需现场确认和明确授权。
恢复后核对版本、监听、服务状态及后台任务；不以页面能打开作为运动安全验收依据。

全部门禁完成且用户明确同意后才合并 main、打 verified tag。尚未批准推送。
Phase 2 决策已确认：驱动百分比/硬上限均为 100；Web 平移 10 mm/s，其他角速度 10°/s。
boot-stage 仅在 productize 归档，运行 main 未动。以上批准不包含实机激活或重启。
完整候选交付与剩余门禁见 delivery-status.md；最新离线测试证据见 phase9/。
