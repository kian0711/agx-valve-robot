# Studio 任务展示装配

默认关闭。由现有 Web 进程的受信配置同时提供 AGX_TASK_DISPLAY_ORIGIN 和 AGX_TASK_DISPLAY_PORT。前者必须是管理员配置的完整公开来源，后者必须是独立高位回环端口，且与代理模板中的展示端口一致。旧的 display_v1 和 display_login 显式注入仍优先。没有新增控制入口。

启用前确认已安装带 report_tasks 的 agx_task_workflow、Web 包及静态资源，登录服务支持非续期检查，代理参见 deploy/web-login/DISPLAY_V1.md。只授予 task。旧登录或展示资源不兼容时不开放此功能。当前只读状态不能作为放行或停稳依据。

启动展示前检查工作流是否支持 report_tasks、能否导入报告模块，以及四个已安装的页面模块能否读取为非空 UTF-8 文本。若检查失败，保留原页面和原工作流，不启动展示监听器。该检查不能代替同版本构建与安装文件校验。

现有 DogOpsWeb 创建一次。监听器在原控制线程启动后独立启动，页面只在展示监听器就绪时添加区域。绑定失败不自动重试。关闭时先请求结束展示，再执行原关闭流程，最后有界等待展示线程。已有启动流程可能涉及回位，不能为验证展示重启实机。回退时移除两个可选配置并撤销新增代理路径，在受控维护窗口恢复原启动方式。

离线验收使用 test/test_task_display_binding.py，仅提取实际宿主装配语句。用临时存储、模拟桥接、关闭工作流线程的 DogOpsWeb 验证默认行为、单一实例、配置拒绝、绑定失败和关闭。配合 test_task_display_host_v1.py 与 deploy/web-login/test_login_display.py 验证网关和展示服务。
