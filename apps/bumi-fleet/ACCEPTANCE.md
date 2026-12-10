# 演示与管理版源码验收记录

日期：2026-12-10（北京时间）。产品版本：0.4.2-preview。

本记录是开发验证结果，不是资质认证或数字签名证明。用户已明确：保留账号密码，只完善演示/管理，暂不接实机、不重新打包。

## 已执行

- 51 项单元及 HTTP 集成测试通过，覆盖账号与角色、模拟控制、编排、备份恢复、请求去重、控制占用、损坏库保护、重复启动与同日升级备份。
- 源码启动自检此前已覆盖未登录拦截、登录、页面资源和模拟下发。
- 5 分钟隔离验收：实际 300.74 秒，1143 轮业务循环，19824 次 HTTP 请求，中途重启 1 次，没有非预期错误。
- 验收使用三个测试账号、两路并发只读查询，循环下发/停止、重复提交、冲突拦截、只读越权拒绝、编排、业务备份恢复和诊断；重启后确认旧会话失效、历史请求不重放。
- 最终数据库 quick_check 正常，控制线程存活，没有控制线程故障。
- 浏览器验证了使用说明入口、演示流程、权限表和常见问题页面；浏览器无脚本错误。
- `build-exe.ps1 -CheckOnly` 输出版本 0.4.2，只检查参数，未生成新的 EXE。

## 可复现命令

```powershell
python -m unittest discover -s tests -q
python tests/acceptance_run.py --seconds 300 --report data/acceptance-report.json
powershell -NoProfile -ExecutionPolicy Bypass -File build-exe.ps1 -CheckOnly
```

原始本机报告：`data/acceptance-v042.json`（按项目规则排除 Git）。报告记录了下列被测后端文件的 SHA-256，便于区分后续修改：

- `server.py`：`7ad0df20a08b5a9479ea28f1f8fb108c6f38ed8506d098910c59936ab71dccda`
- `accounts.py`：`ee13e8cceff0b4554ea7c474348c7480714ff12c5b10e7c861448813994065cc`
- `maintenance.py`：`ab50efeca8ede2b9a73cd5a0790b8b8d6df3e47f99927c5e4864b9986c9e42e9`
- `requests_log.py`：`447867a33830c3e318355f2d40a29d7bc19158222f54c67ab481ea5b938abdc7`
- `runtime.py`：`0d9398b28c7ed5664197b74836fde0bc045806b36b6e6a840258027651cb9956`
- `product.py`：`52a0bcacc1c5a6543acb9b9fe6e25bb62766dc5256998cf1fe10d3f49a3d784d`

## 验证边界

- 全程仅使用临时数据库和本机模拟设备，不连接机器人，不修改客户账号或业务数据。
- 403/401 等预期的权限拒绝作为成功的保护验证计数，不能把它们描述为请求全部返回 200。
- 未进行长时间（跨小时/天）运行、真实 Wi-Fi、真实机器人、干净 Windows 或新版 EXE 安装测试。
- 当前更新仅限源码预览。旧版 v0.3 EXE 不包含本次新功能。
