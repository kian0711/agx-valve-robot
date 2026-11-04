# Phase 1 安全审查与迁移说明（2026-10-19）

对象：192.168.10.45 / nvidia / dog；仅在独立 productize 工作树开发。
本说明不等于部署许可；实机安装、关联服务重启与真机运动验证均未执行。

## systemd 凭据核实与用户选择

- 系统与 user manager 都是 systemd 249.11-0ubuntu3.20。
- agx-web、agx-arm-driver、hm-motor 的 FragmentPath 均在
  `/home/dog/.config/systemd/user/`，属于 user 服务。
- `systemd-analyze --user verify` 对包含 LoadCredential 的临时 unit 返回 0，
  无未知字段警告。随后另运行独立一次性 user 凭据探针，只使用 /tmp 假数据；
  实测成功交付，属主与运行 UID 一致、权限 0400，进程退出码 0、耗时约 78 ms。
  没有加载机器人代码、真实凭据或操作机器人 unit。
- 依据 [systemd 249 官方文档](https://www.freedesktop.org/software/systemd/man/249/systemd.exec.html#LoadCredential=)，
  凭据经 CREDENTIALS_DIRECTORY 的只读文件提供。本方案不使用加密凭据功能。
  本机 user 单元已实测支持 LoadCredential；真实凭据接入仍由用户部署验收。
- 用户选择 A：systemd 凭据；运行时不可用则以 C 私有 JSON 过渡。
  两种方式统一调用 read_chassis_credentials()。

### 后续由用户执行的迁移（本轮未执行）

1. 在仓库外准备 `/home/dog/.config/agx-studio/credentials/chassis.json`，
   目录 0700、文件 0600，属主为运行用户 dog。用安全编辑器填写 username、password，
   不将值放进命令行、Git、unit 或日志。源文件仍是受权限保护的明文，不宣称加密。
2. agx-web 的 user drop-in 内容：

       [Service]
       LoadCredential=agx-chassis:%h/.config/agx-studio/credentials/chassis.json

   当前 BootHome / DogOpsBridge 在 Web 进程内读取凭据；其他独立服务如需使用，
   必须配置自己的 LoadCredential，不会继承另一个 unit 的凭据目录。
3. 在另行获准的部署窗口，由用户检查 unit、重载并重启有关服务，再验证凭据交付。
   本轮没有修改 live unit、daemon-reload 或重启服务。
4. 文件名固定为 `$CREDENTIALS_DIRECTORY/agx-chassis`。
   systemd 交付文件允许 0400 或 0600，必须当前 UID，拒绝符号链接和非法内容。
   源文件保持 0600；没有使用环境变量传递密码值。
5. 没有目录变量时读取仓库外现有 `~/.config/agx-studio/boot-home.json`，
   强制当前属主、0600、合法字段与大小限制。目录变量存在但凭据无效时，
   报通用错误，禁止静默退回另一组凭据。
6. 实机 boot-home.json 已在仓库外，本轮未移动、修改或输出内容。
   完成迁移后是否移除旧配置中的凭据，由用户后续处理；不得直接删除配置。

## Web 认证与默认值

- production HTTP/WS 绑定 127.0.0.1；debug 采用 mode.yaml 的批准地址。
  参数覆盖不能扩大模式允许的范围。web_port 默认 8082，control_port 默认 8083。
- HM 原始服务维持 127.0.0.1:8094；全部 Web 代理 API 同样要求认证。
- token 来源为 `~/.config/agx-studio/web-token` 或 web_token_file 参数。
  必须当前 UID、0600、普通文件、非符号链接，32–256 字符 URL-safe token。
  缺失/非法时 error，拒绝全部需认证请求，不自动创建文件。
- 全部 POST、/api/* GET、图像和视频流要求 Bearer 或登录 Cookie。
  页面仅下发公开连接参数，不嵌入 Web token。浏览器输入 token 后获得 HttpOnly、
  SameSite=Strict、登录后固定有效 5 天的会话 Cookie；活动不会延长绝对截止时间，过期后需重新输入设备访问令牌，token 不写入浏览器持久存储。
  Cookie 会话在内存中，服务重启后需重新登录。
- HTTP 携带 Origin 时必须匹配白名单；Cookie POST 必须有 Origin。
  没有 Origin 的 Bearer 客户端可用于脚本。production 白名单为当前 web_port 的
  localhost/127.0.0.1 HTTP 来源；debug 使用显式列表。
- WS 握手检查路径、Origin、Bearer/Cookie，拒绝时 HTTP 401/403。
  未升级时没有 WS close frame；处理器另有 4401 防御校验。
  已认证 WS 异常断开仍按原 client/seq 提交 jog_stop；原看门狗与方向互斥保留。
- WS 地址由服务器下发的 control_port 构造，不再硬编码 8083。
- 实机 websockets 16.1，保留现有 legacy 接口，存在弃用警告；迁移属于 Phase 3.4。
- 四类页面均加入 debug 固定红色横幅与 differences 摘要；各自研 ROS 节点记录模式。
  同一进程多节点共享不可变启动快照，不支持热切换。
  load_ros_mode 默认 strict=False；模式/限值/日志异常回退 production + INFO，不阻断节点。
  显式 strict=True 或真正应用速度时仍严格验证，不复用容错缓存来绕过速度检查。
  驱动仅可选导入读取器用于日志，没有新增 valve_detector 包依赖；Phase 7 迁到公共包。
- production 启用后，现场电脑通过 AGX_PUBLIC_WEB_ORIGINS 配置的固定 LAN / 蒲公英网页来源访问；直接访问设备的 8082/8083 仍不开放。SSH 隧道同时转发两端口：

       ssh -L 8082:127.0.0.1:8082 -L 8083:127.0.0.1:8083 dog@192.168.10.45

  然后打开 http://localhost:8082 。实机当前仍为旧版本，本轮未改变监听地址。
- debug LAN 仍为 HTTP，本轮未部署 TLS；传输限制由部署阶段处理。

## 审计与只读诊断

- RotatingFileHandler 默认 `~/agx_arm_ws/records/audit.log`，audit_log_path 可配置。
  单文件 5 MiB，旧日志仅重命名移动到 audit-archive，保留全部历史，不自动删除。
  新建及归档日志均为 0600，不跟随符号链接；磁盘留存需后续人工维护。
- JSON 行记录带时区时间、模式、TCP 来源 IP、散列会话标识、接口、命令、数值参数与结果。
  不记录 Authorization、Cookie、密码、token、任意请求体或异常文本。
  jog_heartbeat 不逐条写；断开停止单独记录。SSH 隧道来源地址是隧道对端。
- production /api/diag/* 为 404；debug 仍需认证。
  status 仅固定 unit 的 is-active；logs 仅固定白名单 unit 的 journalctl，最多 500 行；
  params 为参数脱敏副本。含敏感关键字的日志条目整条隐藏，已知 Web token 也会替换。
  非白名单 unit 和非法参数拒绝；没有 shell、诊断写入或控制操作。
- 审计目录不可写会在创建硬件对象前阻止 Web 初始化。测试仅用临时目录。

## 浏览器底盘密码

chassis_ui / dog_ops_ui 的 localStorage 仅存 username。
加载时立即把旧对象规范化为 username，非法旧值移除，不等待后端登录才清理。
不再使用浏览器保存的密码自动登录；底盘连接由后端会话保持，刷新页面读取状态。
速度等非敏感存储保持原状。

## sudo 与 Wi-Fi helper 只读审查

- sudo -n -l 确认 dog 仍有 `(ALL : ALL) ALL`，以及仅无参数的 root NOPASSWD helper。
  没有修改 sudoers。通用 sudo 权限仍宽，Web 认证没有消除此系统权限风险。
- `/usr/local/sbin/agx-jetson-wifi` 属主 root、0755；SHA-256：
  `2a4ef5673f6210bab35e1f986549c22ef877ef4c1bc5b28aaa0f01af4038ed2a`。
- stdin 最多 4096 字节 JSON，字段/action 白名单，不拼 shell。
  网卡须由 NetworkManager 枚举且为 Wi-Fi；AP 来自扫描结果。
  SSID 校验 UTF-8 长度和控制字符；密码拒绝换行并校验 WPA 格式；remember 须布尔。
  不接受用户 D-Bus 路径，不支持企业认证；连接失败会尝试恢复原连接。
- 维护项：解析请求前会建立 SystemBus；类型校验不全面，但通用异常不输出密码。
  helper 有持久化网络连接的 root 能力；本轮仅审阅，未执行、扫描或修改网络。
- 按用户选择，scan/connect 仅 debug + 认证后开放，production 为 404。
  status 两种模式均需认证，仍只读。


## Phase 1 条件审查修正

- 全部 ROS 日志调用点明确 strict=False；包含限值文件缺失、调试速度越界和普通异常的测试。
- Cookie 认证成功可更新时间，但空闲与绝对截止均固定在登录后 5 天；HTTP 响应下发剩余时间，前端提前 5 分钟提示。
  WS 逐条消息重新认证并续期；过期关闭 4401，同时保留原连接 finally 的 jog_stop。
- stop/cancel/stop_nav 收到 401 时，浏览器红色警示与弹窗明确“停止未生效，请使用实体急停”。
  停止接口仍要求认证。登录限流不影响已有有效会话或 Bearer 发出的停止请求。
- 登录失败按来源 IP 计数：60 秒内 5 次失败，之后 429 + Retry-After；失败与限流均审计。
  不使用客户端可伪造的 X-Forwarded-For 作为来源，不记录令牌内容。
- 仅用户手工执行 `bash deploy/install.sh --init-web-token` 才创建 token。
  本阶段 install.sh 只做此初始化，不安装代码/unit、不创建 mode.yaml、不操作服务。
  生成使用 secrets.token_urlsafe(32)，0600、当前属主，已有路径包括符号链接均不覆盖。
  本轮只测试临时路径，没有创建实机 token。
- return_initial_pose.py 的两处 8082 状态请求统一从私有 web-token 读取 Bearer；
  读令牌失败时不发请求。仅用假 OPENER 验证，没有运行回位脚本或创建 ROS 节点。
- 只读扫描 nero_autostart、boot、src/hrsnav 的脚本：startup.py 无直接 8082 API 调用，未修改。
- production SSH 隧道必须保留相同本地端口：

       ssh -L 8082:127.0.0.1:8082 -L 8083:127.0.0.1:8083 dog@192.168.10.45

  用 http://localhost:8082 或 http://127.0.0.1:8082 访问。
  需要经 LAN / 蒲公英访问时，在 AGX_PUBLIC_WEB_ORIGINS 中列出完整的固定来源，逗号分隔。系统不信任任意 Host 或转发头。8083 改端口也与页面下发配置不符。
