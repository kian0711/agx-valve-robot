# 当前项目完整源码快照（2026-11-04）

本分支以 main 的 `38e03b249a508adb0d56ac381553f5add166f5ca` 为基线，补入当前运行工作空间 `/home/dog/agx_arm_accept_20261020` 的完整源代码，而不是仅上传视频模块。基线已有但实机快照中不存在的文件保留，未自动删除历史功能。

## 内容与位置

- `src/`、`boot/`、`ci/`、`deploy/`、`deployment/`、`docs/`、`patches/`、`test_support/`、`tools/`：当前实机源码、SDK、测试与部署资源。
- `deployment/current-web/`：当前 Nginx 配置、网页附加脚本、UI 部署文件和 WebRTC 视频服务。`sites-available/agx-studio` 为最终生效配置；旧的 prepare/apply 脚本仅保留实现记录，不应代替最终配置直接重放。
- `deployment/current-runtime/`：当前 systemd 服务、覆盖配置、登录页面服务源码及 accept-launch 启动包装脚本。私密配置仍通过设备外部配置文件加载。
- `deployment/ui-authoring/`：本次网页样式与布局生成脚本。
- `CURRENT_SNAPSHOT_MANIFEST.json`：各快照文件路径、Git blob SHA-1、模式和大小，包含 Linux 符号链接。

未提交构建目录、install、日志、相机照片、缓存、虚拟环境、历史备份、设备账号配置或密钥。厂商 SDK 的共享库和链接属于源码依赖，保留。源码与 install 中可唯一映射的 Python/HTML/JS/CSS 文件已比较，未发现差异。

## WebRTC 部署说明

`deployment/current-web/arm-video-rtc/` 对应设备 `/home/dog/arm-video-rtc/`。使用 Python 3.10 系统 OpenCV/Numpy，以及独立虚拟环境内的 requirements.lock 依赖。服务由用户 systemd 的 `agx-arm-video.service` 管理，监听 `127.0.0.1:8097`，由已登录校验的 Nginx 路由代理。服务只读取 `127.0.0.1:8082/frame/color.jpg?live=webrtc` 相机缓存，不发送机器人控制命令。

传输为 VP8，480 像素宽、最多 15 fps、最多两路会话。只保存最新帧，页面隐藏或画面收起时释放连接，视频异常自动回退图片预览并重试。CPUQuota=60%，MemoryMax=300M。不会重启控制后端。

迁移时先按实际目录检查 Nginx alias、脚本路径、systemd ExecStart 与私密配置文件引用，创建独立 venv 并安装锁定依赖。备份已有配置，通过 `nginx -t` 后才 reload。不要直接启动多套机械臂或底盘节点。

## 已完成验证

- 接收 30 帧 480×360 视频，时间戳单调递增；会话关闭后相机轮询停止。
- 非同源协商拒绝，未登录的视频代理请求返回 401。
- 浏览器约 12–16 fps；停掉独立视频服务后自动切回图片，恢复服务后自动重连，控制状态保持在线。
- 视频运行时本机机械臂状态接口三次返回 200，耗时 23/58/23 ms；视频进程约 120 MB 内存，一次五秒采样约占单核 29%。
- 未为上传或验证执行任何机器人动作。未重新验证整个历史项目的硬件功能。

网络往返时延不是相机采集到显示的端到端时延，不承诺零延迟或小于 100 ms。
