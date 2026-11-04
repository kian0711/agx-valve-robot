# 现场修复集成审核报告（2026-10-20）

## 分支与范围

基点1243b4412b2ee72560453ee39e0374bf5dfa9eb7，开始时干净；集成分支integrate/field-20261020，工作目录/home/dog/agx_arm_ws_productize。
productize分支指针保留1243b44；live main仅只读参考，未覆盖源码或索引。没有merge、cherry-pick、整文件覆盖、部署、服务重启、CAN/电机操作或真实凭据读取。所有构建/测试产物仅在/tmp。

## 提交与路径映射

| 组 | 提交 | 旧模块 → 新包位置 |
| --- | --- | --- |
| A | 3b20175 | arm_ui → agx_studio_web/static/arm_ui-1.html；web_arm/web_camera_valve → agx_studio_web同名模块。连接/按键反馈、认证下HTTP hold回退、开机回位展示。 |
| B | 945f91f | dog_ops_bridge → agx_task_workflow；界面 → agx_studio_web/static。统一凭据读取、恢复前重连，重新检查急停/连接/导航。 |
| C | 085c45e | initial_pose/saved_pose/continuous_jog → agx_arm_bridge；恢复编排 → agx_task_workflow；状态/UI → agx_studio_web。初始目标内缩、已到位免运动、点动与规划就绪分离。hrsnav原路径保留Bearer。 |
| D | 142bdf3 | arm_bridge/continuous_jog/limit_recovery/saved_pose → agx_arm_bridge；UI → agx_studio_web/static；agx_arm_ctrl与兼容launch原路径。J位置流、锚定积分、双重校验、独立停止与停稳确认。 |
| D收尾 | 见交付git log | 先检查正常关节反馈再切换SDK模式；更新五补丁元数据及审核报告。 |

旧模块指live的valve_detector/valve_detector目录，新包均在src/agx_arm_ros/src下。旧valve_detector继续作为兼容别名，未覆盖别名文件。Phase6历史快照保留，field快照单独维护。完整逐组说明见同目录A/B/C/D文档。

## 测试过程与边界

按包独立进程，production/debug矩阵，PYTHONDONTWRITEBYTECODE=1、-p no:cacheprovider及强制离线审计。临时HTTP/WS使用随机回环端口，不访问8082/8083/8094，不构造真实硬件对象。

| 组 | 每模式结果 | 范围 |
| --- | --- | --- |
| A | 473通过、0失败 | Web全套 |
| B | 476通过、0失败 | Web全套 |
| C | 482通过、0失败 | Web全套 |
| D | 715通过、0失败、1跳过 | Web496、HM85、driver134 |
| D收尾 | 见文末最终结果 | Web新增两项启动成功/反馈失败假SDK测试 |

首轮问题如实保留：A旧快照预期变化；B两项夹具误清空资源环境；C七项旧AST夹具缺planning_reason；D三包同进程的同名模块收集冲突。均修复后复测，不通过xfail/跳过业务用例消除失败。
12包只在/tmp构建安装，D收尾只重建受影响驱动再对安装产物回归。CMake通用测试仍BUILD_TESTING=OFF；六新包用例由旧业务测试包组织，无独立计数。版权检查为原有跳过，不算通过。

## 硬约束与未移植项

- 保留production百分比100/100、Web10mm/s及10度/秒、模型位置/速度、反馈距离、租约/看门狗和示教互斥；debug不绕过守护。
- 回退余量改为2度、触发0.25度、回退速度仍1度/秒；保留0.002rad准入，不引入live的0.005rad放宽。
- 不新增Nero gripper_flange/link5、gripper_base/link5碰撞排除：缺可靠几何验收依据，保留原检查。
- URDF/J6数值不改，厂家/固件依据仍待补齐。
- rosdep完整复现、容器、托管CI及全部真机验收仍未完成；本轮不推送远端。

## E：保持WIP，不提交

原始补丁/tmp/wip-field-20261020-1719.patch，SHA256 dc0d96afeaae49115b0db2a71f456c2c594f0d762b306a50541d29ba4f277875。
只在/tmp/agx-field-integrate-20261020/wip-reference由95407ac导出并应用；未应用到集成分支。

三个相关测试文件每模式40通过、0失败。但新增候选oneshot兼容检查每模式1失败；该进程同时收集的原BridgeTests为26通过。失败证据是快速回位直接arm.submit(saved_pose_move)，没有调用受管_launch_return/MotionUnits入口，不满足候选oneshot执行/取消句柄边界。
因此整组保留：上一帧速度、前瞻补偿、快速回位新路径、对应三个试验测试文件及其余WIP诊断均未移入。旧布局测试通过不代表产品化兼容。未来应先将快速回位重构为受管分支，再验互斥/取消；前瞻另验首帧、速度阶跃和制动。

## 上游补丁

五份series在固定cf618ec0978d4e410728c2bdaf9ecf3b2e5e0252上顺序apply --check/--index成功，25个驱动包文件及2个隔离插件逐字节一致。第五份为基点驱动的范围限定增量，不含WIP。
最终重放目录/tmp/agx-field-integrate-20261020/driver-replay-D-final；tree=81c7c83b7d4c3e8241fbfea883eb4e80105c7774。
upstream.json的当前series/tree/守护摘要一致；historical_phase9保留四补丁旧记录。历史bare fork没有修改，没有创建/推送远端fork。

## 现场验收建议（需另行授权）

| 项目 | 核验内容 |
| --- | --- |
| 停止 | 松手、移出、失焦、触控取消、断网后关闭租约与输出；真实停稳前不开放新点动；普通规划仍完整取消/停止。 |
| 断连/认证 | WS失联安全停止后回退HTTP，HTTP心跳中断停止；401醒目提示实体急停；重新登录不续跑旧指令。 |
| 回位 | 重连后复查急停/导航，目标按2度余量内缩；已到位免运动；oneshot互斥、取消、超时和真实关节到位核验。 |
| 点动 | J模式下各轴/关节跟踪、连续启停；MoveIt落后不误挡Servo，规划前显式对齐，pending期间禁止新动作。 |
| 限位 | 保留模型/SDK交集、0.002rad准入、仅向内回退、1度/秒回退；两模式限速及守护一致。 |
| 失败恢复 | 启动反馈失败不修改模式开关；退出Servo恢复自动模式；异常不误报到位，不自动继续导航或阀门流程。 |

离线假对象测试不能替代真实停止时序、碰撞与回位路径验收。本报告不授权merge、部署或运动操作，等待用户审核。

## 证据

根目录/tmp/agx-field-integrate-20261020/，含A-*.xml、B-fixed-*.xml、C-fixed-*.xml、D-final-*.xml、D-gate-*.xml、final-gate-installed-*.log、reports/{production,debug}/summary.json、WIP-*.xml和WIP-policy-*.xml。
补丁证据见patches/agx_arm_ctrl/field-integration-review.json及upstream.json。最终HEAD和diffstat以交付消息/git log为准，正文不自引用本次文档提交哈希。

## 最终安装产物结果

production/debug每模式：Web498通过、HM85通过、driver134通过及原版权检查1跳过；合计717通过、0失败、1跳过，收集718。两模式合计1434通过、0失败、2跳过。整体语句/分支覆盖率41.62%，两个模式隔离拒绝记录均0。

最终日志final-gate-installed-production.log、final-gate-installed-debug.log；driver增量安装构建日志final-gate-build.log。源码与/tmp安装产物均已验证，未部署live。
