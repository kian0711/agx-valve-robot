# Phase 9：离线测试、覆盖率与 GitHub Actions

本页记录 ba8f0b9 提交时的 Phase 9 结果（689 项/模式）。后续模板回归与文档交付收尾见 ../delivery-status.md，证据独立存于 phase9-closeout/；本页原报告和归档保留。

## 范围与结果

目标是远端 /home/dog/agx_arm_ws_productize 的 productize 分支。未部署、未操作 CAN、未启动或重启服务。
用户确认 GitHub Actions；本轮不推送或触发远端流水线。未进入 Phase 10，未合并 main 或创建 verified tag。
独立 /tmp/agx_phase9 构建完整应用依赖链 12 包；只读使用系统 ROS Humble 和已安装第三方依赖，没有使用 live install overlay。
CMake 使用 BUILD_TESTING=OFF，模型/消息包的通用 linter 不纳入本轮三包应用测试。

| 模式 | valve_detector | hm_motor_control | agx_arm_ctrl | 总计 |
| --- | --- | --- | --- | --- |
| production | 469 通过 | 85 通过 | 134 通过、1 跳过 | 689，0 失败、0 错误 |
| debug | 469 通过 | 85 通过 | 134 通过、1 跳过 | 689，0 失败、0 错误 |

每个模式均运行 colcon test 与 colcon test-result --all --verbose，比 Phase 8 的 658 项增加 31 项。
跳过的是上游原有 copyright 测试（没有完整版权头）；未新增 skip/xfail 掩盖业务或安全失败。
两个最终模式的隔离拒绝记录均为 0。早期探测阻止旧测试读取真实配置，探测日志保留，没有清除历史记录。

## 测试发现与模式矩阵

三个包的 setup.py 声明 pytest/pytest-cov，package.xml 声明对应测试依赖，setup.cfg 固定 testpaths=test。
包根 conftest 向父目录寻找 test_support，直接 pytest 和 colcon 使用同一插件。
插件在收集模块之前启用 Python audit hook，将 HOME、XDG_CONFIG_HOME、XDG_STATE_HOME 放到独立 /tmp 目录。
自动 fixture 为每个测试设置 AGX_MODE；没有指定命令行模式时，普通 pytest 函数参数化 production/debug。
unittest.TestCase 不支持 pytest 参数化，完整验收必须执行两个独立进程矩阵；CI 和脚本均这样运行。
专门验证其他模式或配置优先级的用例可在自身夹具中覆盖环境。既有守护双模式参数保留。

## 硬件审计与隔离

| 引用类型 | 实际处理 |
| --- | --- |
| HM | FakeCAN/FakeBus；新增测试禁止后台线程启动 |
| SocketCAN 身份 | patch socket.socket 和站点配置，只验证拒绝/映射 |
| SDK/机械臂 | 纯函数守护；驱动集成用 AST/Mock，不创建机械臂对象 |
| systemctl/后台动作 | Mock runner 或 patch subprocess；unit 按文本审阅 |
| 8082/8083/8094 | URL/Origin 数据断言或假 opener；不访问实机端口 |
| HTTP/WebSocket | 127.0.0.1 随机端口，真实协议、假机械臂/网络适配器 |
| 物理验收 | hardware 标记强制排除；人工清单不执行 |

运行时禁止 Python CAN socket、进程创建、外部网络、三个固定控制端口、真实私有配置访问，以及 live 工作空间和 /etc、/sys 写入。
拒绝事件导致最终门禁失败，即使业务捕获异常也不能悄悄放过。规则测试只输入事件数据，不真的尝试危险动作。
这是已审计 Python 测试的护栏，不是任意原生代码的内核沙箱；CI 不挂载机器人设备或提供机器人凭据。
静态引用清单见归档 test-hardware-audit.json；原外部 test-guard-denials.jsonl 保持原样。

## 修正历史失败

- 限位几何函数只计算目标；改用实际执行验证器断言超出自动回退范围时拒绝。
- 两关节绕路夹具改为完整七关节，另加不完整反馈拒绝测试。
- 自动回退按 0.35 秒稳定窗口推进时钟，补齐执行状态，保留单次执行与 1°/s 断言。
- 后台回位不依赖浏览器心跳；补齐状态结构，分别测试后台执行、反馈过期和执行期限。
- 桥接测试使用明确的 Mock 初始目标，不再读取现场初始位。
- 原有驱动 297 条 flake8 问题和文档字符串问题通过排版修正，不放宽 linter。

两个守护执行 AST 未变；驱动去除文档字符串后仅移动 TYPE_CHECKING 导入。
其余运行代码 AST 未变；setup 增加测试依赖、删除重复 glob 导入，RViz launch 删除未用 Node 导入。
证据见归档 driver-ast-comparison.json 和三个 AST 差异文件。
补丁维护新增 0004-formatting-and-offline-tests.patch，前三份不变。
四份在 /tmp/agx_phase9_apply 顺序 apply --check，树 SHA、25 个驱动文件和 2 个插件与维护分支一致。

## 覆盖率

pytest --cov 记录语句和分支，ci/report.py 合并三包数据；ci/coverage.ini 将安装副本映射回源码，避免重复统计。
两个模式整体均为 **41.31%**（coverage 的语句与分支合计指标）；没有隐藏源文件或任意降低门槛。

| 关键模块 | 语句与分支合计覆盖 |
| --- | --- |
| servo_guard | 99.01%；语句全部覆盖，剩余 1 条分支 |
| teach_guard | 100% |
| HM controller | 78.55% |
| common/mode | 93.38% |

新增边界：反馈 0.8 s 可用、超过拒绝；两路温度 79.999°C 可用、80°C 拒绝；非所有者不能续心跳或夺取控制；zero/clear_error 仅布尔 True 确认可用。
真实硬件、完整 ROS 节点生命周期和部分 Web 路径仍未覆盖；CI 通过不代替物理验收。
报告包含 coverage.xml、coverage.json、HTML、每包 JUnit XML、summary.json 和原始 coverage 数据。

## 复现（已有依赖的开发环境）

从仓库根运行；所有输出必须放 /tmp。不要 source live install。

```bash
bash ci/run-offline.sh production /tmp/agx-ci-production
bash ci/run-offline.sh debug /tmp/agx-ci-debug
```

脚本执行 build、三包 test、test-result 和覆盖率合并；测试失败、数量不足总数 658 或任一包原有数量（467/56/135）或出现隔离拒绝均返回非零。
AGX_CI_REUSE_BUILD=1 仅复用同一已完成 /tmp 构建；更改源码后必须重新构建。
不执行 install.sh、启动脚本、systemd 单元、ros2 run 或硬件脚本。

## CI 与依赖来源

.github/workflows/ros-humble-offline.yml 使用 ros:humble 容器和两个独立模式任务，先 rosdep install，再 colcon build/test/test-result。
checkout/upload-artifact 固定官方 API 核实的提交；checkout 不拉子模块、不保留 Git 凭据。只读仓库权限，没有发布步骤。
ci/bootstrap-container.sh 要求 CI=true 且存在 /.dockerenv；apt/pip/rosdep 仅在 CI 容器执行，本轮没有在实机执行它。

根 requirements.txt 记录原实机版本，其中 pyAgxArm==1.0.0 在 PyPI 不可获得。
Phase 9 初版 CI 依赖固定官方 SDK commit d90e234ba8e408cfa964b38aa9120b3131fc9f85 和下载 SHA256；版本为 1.0.0。
后续只读溯源已找到现场源码对应的官方历史提交 841a625，当前 CI 锁已对齐；详见 ../limit-provenance-review.md。
本轮只在 /tmp 构建这个 SDK wheel，并以该目录作为 SDK overlay，两个模式各 689 项再次通过、0 拒绝记录。与现场对比：235 个 Python 文件一致、api/constants.py 不同、.log/__init__.py 未安装。
现场 SDK 的 Nero J6 上限为 0.959932 rad；初版 CI 固定的较新官方版本为 0.872665 rad。
“现场定制 SDK”这一早期措辞已更正：236 个现场 Python/类型文件与官方 841a625 全部一致。
没有替换现场 SDK，也不视为等价；URDF J6 差异和 SDK 定制限位仍待合并前人工审查。
CI 依赖锁用于离线测试，不是实机 SDK 升级方案。

实机没有 Docker，无法本轮本地执行 ros:humble 容器、rosdep 全新安装或 GitHub 托管任务。
已完成 shell 语法、工作流 YAML/模式/触发器静态检查，以及本机独立 ROS Humble 构建和双模式测试。
容器与托管平台成功状态必须由后续 CI 证据确认；没有推送或触发工作流。

## 证据与未完成项

归档：/home/dog/agx_arm_archive/2026-10-19/phase9/；MANIFEST.json 记录文件 SHA256。
临时报告：/tmp/agx_phase9/reports/production/ 与 debug/，归档另存副本，避免 /tmp 清理后丢失。
本阶段无新增未决【需确认】；CI 平台已选 A。
尚待：真实容器/托管 CI 运行、人审 CI 与硬件清单、现场物理回归、URDF/硬件限位依据审阅；SDK 源码匹配证据见后续溯源报告。
合并前签核见 hardware-acceptance.md；未经后续批准，不部署、不重启、不合并、不打 verified tag。
