# 产品模式与调试模式

适用：productize 候选代码（Phase 0～9），目标 dog@192.168.10.45。
运行目录 /home/dog/agx_arm_ws/main 尚未部署候选。本文件说明后续配置与验收，不会自动切换实机。

## 配置入口与优先级

统一读取器：agx_studio_common.mode；旧 valve_detector.mode 保留兼容入口。
配置默认 ~/.config/agx-studio/mode.yaml，可由绝对路径环境变量 AGX_STUDIO_CONFIG_DIR 改目录。
配置必须为当前运行用户属主、权限恰好 0600 的普通文件；拒绝符号链接、重复键和未知配置项。
不在 mode.yaml 中存放底盘密码或 Web token。

- 文件缺失或通常的格式/权限错误：记录脱敏 error，按 production + INFO 运行。
- AGX_MODE=production 可将 debug 文件降级为 production。
- AGX_MODE=debug 不能把 production 文件或缺失文件提升为 debug。
- 配置只在启动时读取；没有热切换接口。修改文件不改变已运行进程的策略快照。
- ROS/HM 日志配置失败（包括速度配置错误）不得阻止节点启动，兜底 production + INFO。
- 真正使用速度的入口单独严格校验；缺失限值、非法或越界显式速度会拒绝运动/启动相关动作。日志兜底不等于允许运动。

## 两种模式的差异

| 项目 | production | debug |
| --- | --- | --- |
| Web HTTP/WS 默认监听 | 127.0.0.1，端口 8082/8083 | 按 debug.bind_address，可配置局域网监听 |
| Origin | http://127.0.0.1:8082、http://localhost:8082 | debug.allowed_origins 显式白名单，无通配符 |
| 认证 | 控制/API 必须认证 | 同样必须认证 |
| 模块日志 | INFO | debug.log_level，默认 debug |
| 启动提醒/页面 | 无调试横幅 | warning 摘要和红色调试横幅 |
| 只读诊断 API | 404 | diagnostics_api 开启后，认证才允许 |
| Wi-Fi scan/connect | 不提供 | 认证后开放，切网仍需现场安排 |
| 驱动百分比 | 仓库批准值 100 | 未填继承 100；显式数值不得超过 100 |
| Web 速度上限 | 平移 10 mm/s，其余角速度 10°/s | 相同，不因调试而放宽 |
| HM 底层 8094 | 仅 127.0.0.1，通过认证 Web 代理访问 | 相同 |

关节限位、模型速度、Servo/示教互斥、反馈新鲜度、心跳/所有权、HM 温度与 CAN 身份校验始终生效。
停止/取消不依赖速度限值文件，但仍需认证；401 时页面须醒目提示“停止未生效，请使用实体急停”。

## 配置示例

首次创建由未来部署脚本完成，默认为 production；已有配置不覆盖。本轮没有执行安装脚本。
最小产品配置：

```yaml
mode: production
```

调试示例（只供之后独立批准的配置变更使用）：

```yaml
mode: debug
debug:
  bind_address: 0.0.0.0
  allowed_origins: ["http://192.168.10.45:8082"]
  log_level: debug
  diagnostics_api: true
  # speed_percent: 100
```

不覆盖速度时整个省略 speed_percent 键。不要写 null、字符串、布尔值或非正/非有限数。
模板现使用注释数值示例；只把 mode 改为 debug 即可继承批准的生产速度。
limits.yaml 的源码在 deploy/config，安装后由 share/agx_studio_common/config/limits.yaml 读取；mode.yaml 不能提高硬上限。
当前 production.speed_percent 与 speed_percent_hard_max 都为 100，故 debug 不能再提高百分比。

## 访问与令牌

production 使用相同的本地端口建立 SSH 隧道：

```bash
ssh -L 8082:127.0.0.1:8082 -L 8083:127.0.0.1:8083 dog@192.168.10.45
```

访问 http://localhost:8082 或 http://127.0.0.1:8082；改成 18082/18083 会与 Origin 白名单不匹配。
debug 从明确列入 allowed_origins 的地址访问；地址含协议和实际浏览器端口，不含路径或通配符。
Web token 在仓库外 ~/.config/agx-studio/web-token，0600；仅用户手工初始化，禁止将值粘贴到聊天或日志。
会话滑动过期、重新登录提示及停止失败行为详见 phase1-deployment-checklist.md。
底盘凭据统一经 credentials 读取：优先 systemd 的 CREDENTIALS_DIRECTORY，过渡 JSON 也必须仓库外、当前属主、0600。

## 后续切换与验收流程（本轮未执行）

1. 审阅候选提交、配置差异和回滚备份，先完成 docs/phase9/hardware-acceptance.md 的发布前安排。
2. 初次配置由已审阅部署脚本创建 production；保留已有 mode.yaml，不覆盖真实凭据。
3. 用户后续切换时先备份配置到仓库外，保持 0600，选择上面一种模式并核对 Origin 与速度字段。
4. 检查服务环境是否设置 AGX_MODE=production；它会使 debug 配置继续按产品模式运行。
5. 仅读取 agx-mode get/log-level/speed-percent 可检查候选策略；应从已审阅安装前缀运行，不执行 boot 启动器或构造节点。
6. 切换生效需要单独批准并由用户在现场重启相关服务；本文件不授权或执行重启。
7. 用户验证监听、认证、日志、横幅、诊断和运动停止链路；通过后再明确批准合并 main 与 verified tag。

离线复现：ci/run-offline.sh 的 production/debug 双进程矩阵，所有配置、构建和报告都放 /tmp。
不能用 CLI 返回模式正确替代实际服务状态或真机验收。详情见 phase9/README.md、security.md 和 phase1-deployment-checklist.md。
