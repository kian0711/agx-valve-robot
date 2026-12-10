# 涵锐杉集群控制系统 v0.3 安全与交付边界

## 已实现

- EXE 使用 Nuitka 编译 Python 后端，交付物不包含项目 .py 或 .pyc 源码文件。静态 HTML/CSS/JavaScript 是浏览器资源，仍可读取，不应存放密钥或可信权限逻辑。
- 首次启动在本机原生窗口设置管理员；没有默认账号、默认密码或开放注册接口。账号由管理员创建，可分配管理员、操作员、只读角色并停用。
- 密码使用独立随机盐和 PBKDF2-HMAC-SHA256（600,000 次）哈希保存；不使用可逆密码加密，不记录密码。
- 会话使用随机 Cookie（HttpOnly、SameSite=Strict），服务端检查每次请求；最长 8 小时，30 分钟无操作过期。状态轮询不延长超时。
- 写接口检查会话 CSRF 令牌、JSON 类型、Origin、Host。只能监听 127.0.0.1；本机 HTTP 不配置 Secure Cookie，不能直接改为对外监听。
- 改密、停用与退出使相关会话失效；重启清空全部会话。5 次登录失败后按服务范围限流一分钟。
- 服务端按角色校验，不以隐藏按钮作为权限保护；操作日志记录账号身份。

## 不作虚假承诺

- 本地 EXE 不能保证不可逆向、不可补丁或不可复现。能读取程序与数据的本机管理员不属于此版本能够抵御的攻击者。
- 此版本未实现商业许可证、硬件绑定、远程授权撤销、在线账号同步或防复制激活。账号控制不等于购买授权。
- 未做代码签名；正式外发需要发布者自己的签名证书。没有冒用厂商签名或关闭系统安全保护。
- SQLite 的业务记录不是加密数据库；密码只有哈希。客户需使用受权限保护的 Windows 账号保存本地数据。
- 首次管理员初始化保护只防止重复创建，不抵御恶意本机管理员。遗忘全部管理员密码时没有默认后门，需走受控人工恢复流程。
- 当前是模拟演示版，不加载机器人 SDK，不具备实机运动控制或急停能力；未进行真机或干净 Windows 虚拟机验收。

## 构建和验证

构建环境：Python 3.13、Nuitka 4.4.2、zstandard 0.26.0，Windows x64，Nuitka 管理的 Zig 工具链。
运行 build-exe.ps1；编译缓存和 EXE 均在 Git 忽略的 build/ 中。交付 release/，不把客户数据库、凭据、构建中间文件或私有源码打入客户包。

EXE 自检：`HanRuiShan-Fleet-Demo.exe --self-test-report <报告路径>`。
自检使用临时库和随机测试账号，不访问正式用户数据库，不存在跳过正式账号认证的路径。

首次运行默认数据目录：`%LOCALAPPDATA%\HanRuiShan\FleetControl`。替换 EXE 不会覆盖此目录。旧开发版 data/ 不自动复制进客户环境。

参考：
- https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html
- https://nuitka.net/user-documentation/user-manual.html
