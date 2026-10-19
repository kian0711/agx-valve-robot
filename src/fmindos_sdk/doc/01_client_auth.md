# 01 客户端与用户

### `NavClient`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient` |
| 函数原型 | `NavClient(base_url: str | None = None, timeout: float | None = None)` |
| 功能概述 | 创建 SDK 客户端。 |
| 参数 | `base_url`：机器人地址；一般无需传入，使用 SDK 默认目标即可。 默认 `None`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。 |
| 返回值 | 返回客户端对象。 |
| 备注 | 创建后先调用 login()；不需要手动传鉴权信息。 |

### `NavClient.login_with_password`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.login_with_password` |
| 函数原型 | `NavClient.login_with_password(username: str, password: str, *, base_url: str | None = None, timeout: float | None = None) -> NavClient` |
| 功能概述 | 创建客户端并立即用用户名和密码登录。 |
| 参数 | `username`：用户名。<br>`password`：密码。<br>`base_url`：机器人地址；一般无需传入，使用 SDK 默认目标即可。 默认 `None`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。 |
| 返回值 | 返回已登录的客户端对象。 |
| 备注 | 登录成功后，同一个客户端后续调用会自动鉴权。 |

### `NavClient.login`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.login` |
| 函数原型 | `NavClient.login(username: str, password: str) -> Any` |
| 功能概述 | 使用用户名和密码登录当前客户端。 |
| 参数 | `username`：用户名。<br>`password`：密码。 |
| 返回值 | 返回登录后的用户信息。 |
| 备注 | 登录成功后，同一个客户端后续调用会自动鉴权。 |

### `NavClient.login_as`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.login_as` |
| 函数原型 | `NavClient.login_as(username: str, password: str) -> 'NavClient'` |
| 功能概述 | 登录当前客户端，并返回该客户端以便链式调用。 |
| 参数 | `username`：用户名。<br>`password`：密码。 |
| 返回值 | 返回已登录的客户端对象。 |
| 备注 | 登录成功后，同一个客户端后续调用会自动鉴权。 |

### `NavClient.user_info`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.user_info` |
| 函数原型 | `NavClient.user_info() -> Any` |
| 功能概述 | 获取当前登录用户信息。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.users_limited`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.users_limited` |
| 函数原型 | `NavClient.users_limited() -> Any` |
| 功能概述 | 获取受限用户列表。 |
| 参数 | 无 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.user_limited_create`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.user_limited_create` |
| 函数原型 | `NavClient.user_limited_create(username: str, password: str) -> Any` |
| 功能概述 | 创建受限用户。 |
| 参数 | `username`：用户名。<br>`password`：密码。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.register_limited_user`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.register_limited_user` |
| 函数原型 | `NavClient.register_limited_user(username: str, password: str) -> Any` |
| 功能概述 | 创建受限用户。 |
| 参数 | `username`：用户名。<br>`password`：密码。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.register_user`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.register_user` |
| 函数原型 | `NavClient.register_user(username: str, password: str) -> Any` |
| 功能概述 | 创建普通调用方可使用的 SDK 用户；当前行为等价于创建受限用户。 |
| 参数 | `username`：用户名。<br>`password`：密码。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |

### `NavClient.user_limited_delete`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.user_limited_delete` |
| 函数原型 | `NavClient.user_limited_delete(user_id: int) -> Any` |
| 功能概述 | 删除指定受限用户。 |
| 参数 | `user_id`：受限用户 ID。 |
| 返回值 | 返回业务数据，通常为字典或列表。 |
| 备注 | 需要先登录；登录后自动鉴权。 |
