# 最终网络 Web 入口（2026-10-26）

## 地址与部署范围

- 正式操作入口：http://172.16.1.238/studio
- 机器狗：http://172.16.1.238/dog-ops
- 电机调试：http://172.16.1.238/hm-motor
- 网络状态：http://172.16.1.238/network
- 设备上 Nginx 80 反向代理 HTTP 127.0.0.1:8082；同源 `/control` 转发 WebSocket 127.0.0.1:8083。
- Web user unit 固定 `AGX_PUBLIC_WEB_ORIGINS=http://172.16.1.238`，保留原有 loopback 隧道来源。
- 已配置的公网/组网来源使用当前浏览器同源端口；本地隧道使用内部控制端口，不依赖旧局域网 IP。
- 只更新 Web 公共模块、Web HTTP 权限检查与 Web user unit 的入口参数。不得更改现场 HM 未提交代码、live main 或 productize，不重启运动服务。

## 验证与操作边界

- production/debug 各 102 项离线 HTTP/WS/认证回归通过；浏览器 URL 合成测试 6 项通过。
- Windows 客户端直接访问四页均 HTTP 200；未认证 WebSocket 被 401 拒绝。
- 生产模式网络状态可读，Wi-Fi 修改接口仍只在 debug 开放；认证、Origin、停止与限速门禁不放宽。
- 部署后验证带认证 GET、Cookie 登录、WebSocket upgrade、相机 JPEG、地图图片和服务稳定性；不发送实际运动命令。
- 现场回位曾报 `RuntimeError: 机械臂反馈不新鲜`，开机门禁为 failed；需要操作员完成恢复/回位核验后才能执行受门禁约束的动作。
- HM 当前未连接/未读取参数时，操作员须完成连接及参数读取后才可使能。地图实时坐标需要现场在正确地图完成定位。
- 不应把上述物理准备和安全拒绝误报成网络故障，也不能以“所有指令”为由绕过。

## 运维与回滚

部署记录保存到 `~/agx_arm_archive/final-network-20261026-*/`，包含原 Web 文件、入口 unit、SHA256、测试结果和 Web-only rollback 脚本。回滚只恢复 Web 文件及 Web 入口参数，再单独重启 agx-web，不调用整套验收切换或旧 live 回滚。

后续从源码重建前保留本次 Web 提交；凭据继续从现有仓库外配置/LoadCredential 读取，不复制到 Git。
