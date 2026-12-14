# 机械臂视频接入与验收

## 在线 WebRTC

唯一服务源码仍在 `/home/dog/arm-video-rtc/server.py`。该外部目录没有独立 Git 仓库。
`server.patch` 只记录对已登记服务源码的差异，原始文件 SHA-256 为
`6a9dd24248636a11b59eafa31b31d2fb8f7621382c42c68782c35356f5526c4c`。
已经应用该差异的机器无需重复应用。新机在统一写锁中核对基线及补丁预检后，才可应用到登记位置。
`ros_frames.py` 直接从总入口的本目录导入。原有 systemd 用户服务、代理鉴权、API、会话数、租约、VP8 和 JPEG 回退入口保持不变。

仅在有观众时以 best effort、深度 1 订阅现有 `/camera/color/image_raw/compressed`。
相机原生 MJPEG 仅解码一次，不经过网页的 JPEG 编码和本机 HTTP 轮询。各会话共享一次预处理，保留独立 VP8 拥塞控制。接入时间是 ROS 回调开始时的单调时钟。
ROS stamp 只用于去重。健康接口中 `source_fetches` 表示交给 WebRTC 的新输入帧数，
`duplicate_stamps` 和 `skipped` 分别记录重复时间戳和因限频、繁忙或过期放弃的帧。
`frame_age_ms` 只表示最新 ROS 接入帧到查询时的年龄。视频断流时不重复投递旧图。

## 网页会话接入点

`agx_studio_web.camera_media.CameraMedia` 只负责图像。由网页维护会话在
`web_camera_valve.py` 集成。保持入口鉴权、原有 per-stream FrameBudget、回调
队列、线程关闭、识别 JSON、照片元数据以及控制逻辑不变。

1. 在启动图像线程前创建 `self.media = CameraMedia(self.bridge)`。
2. 当前 `_encode_image(msg, name, received_at)` 调用 `self.media.put(name, msg, received_at)`。
   传入接收时的时间戳。没有图像线程的分支在 `_image` 通过预算后直接存入。
   移除原先每帧执行的两个 JPEG 编码和旧图像缓存。无需增加订阅。
3. 在已鉴权的 JPEG 路由通过 `raw, at = node.media.get(name, live='live=' in self.path)` 取图。
   未取到图返回原有 503。MJPEG 使用 `get(name)`，每个连接只发送更新过的 at。
   所有 get 均在 HTTP 工作线程中执行，不持有 node._lock，不在 ROS 回调执行。
4. 拍照调用 `jpeg, at = self.media.get(source)`，只在原锁内取检测结果，
   保留 `PhotoStore.capture(jpeg, source, time.monotonic()-at, metadata)` 的过期校验。
   color 和 valve 用质量 85 的原尺寸 JPEG。只有低清 color 使用 480 宽、质量 60。
5. 按 `docs/RUNTIME_MAINTENANCE.md` 先做离线回归和运行审计。
   仅在依赖一致且设备空闲时通过 `tools/reload_runtime.py web` 重载。
   不要为视频更新安装其他会话的识别或机械臂变更。

## 验证

在总入口写锁中从工作区根目录加载 ROS Humble 环境，将本目录、
`src/agx_arm_ros/src/agx_studio_web` 和 `src/agx_arm_ros/src/agx_studio_common`
加入 PYTHONPATH，用服务虚拟环境 Python 执行
`-m unittest discover -s deploy/arm-video-rtc -p 'test_*.py'`。
服务验证用登记目录的 `check_video.py`，它临时建立一个接收会话并验证结束后取流停止。
