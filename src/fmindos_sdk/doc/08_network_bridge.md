# 08 话题转发 Network Bridge

说明：这些函数在本机生成并启动话题转发配置，方便客户侧程序接收机器人话题。

### `NetworkBridgeConfig.udp_sender`

| 项目 | 内容 |
|---|---|
| 函数名 | `NetworkBridgeConfig.udp_sender` |
| 函数原型 | `NetworkBridgeConfig.udp_sender(*, local_address: str, remote_address: str, receive_port: int, send_port: int, topics: list[str], max_packet_size: int = 1400, **kwargs: Any) -> 'NetworkBridgeConfig'` |
| 功能概述 | 创建 UDP 发送端配置，把本机话题转发到对端。 |
| 参数 | `local_address`：本机地址。<br>`remote_address`：对端地址。<br>`receive_port`：本机接收端口。<br>`send_port`：对端接收端口。<br>`topics`：要转发的话题列表。<br>`max_packet_size`：UDP 每个网络包的最大字节数；大消息会自动拆包。 默认 `1400`。<br>`**kwargs`：附加配置项；一般无需传入。 |
| 返回值 | 返回转发配置对象。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `NetworkBridgeConfig.udp_receiver`

| 项目 | 内容 |
|---|---|
| 函数名 | `NetworkBridgeConfig.udp_receiver` |
| 函数原型 | `NetworkBridgeConfig.udp_receiver(*, local_address: str, remote_address: str, receive_port: int, send_port: int, max_packet_size: int = 1400, **kwargs: Any) -> 'NetworkBridgeConfig'` |
| 功能概述 | 创建 UDP 接收端配置，接收对端话题并在本机发布。 |
| 参数 | `local_address`：本机地址。<br>`remote_address`：对端地址。<br>`receive_port`：本机接收端口。<br>`send_port`：对端接收端口。<br>`max_packet_size`：UDP 每个网络包的最大字节数；需与发送端保持一致。 默认 `1400`。<br>`**kwargs`：附加配置项；一般无需传入。 |
| 返回值 | 返回转发配置对象。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `NetworkBridgeConfig.tcp_server`

| 项目 | 内容 |
|---|---|
| 函数名 | `NetworkBridgeConfig.tcp_server` |
| 函数原型 | `NetworkBridgeConfig.tcp_server(*, port: int, topics: list[str] | None = None, **kwargs: Any) -> 'NetworkBridgeConfig'` |
| 功能概述 | 创建 TCP 服务端转发配置。 |
| 参数 | `port`：端口号。<br>`topics`：要转发的话题列表。 默认 `None`。<br>`**kwargs`：附加配置项；一般无需传入。 |
| 返回值 | 返回转发配置对象。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `NetworkBridgeConfig.tcp_client`

| 项目 | 内容 |
|---|---|
| 函数名 | `NetworkBridgeConfig.tcp_client` |
| 函数原型 | `NetworkBridgeConfig.tcp_client(*, remote_address: str, port: int, topics: list[str] | None = None, **kwargs: Any) -> 'NetworkBridgeConfig'` |
| 功能概述 | 创建 TCP 客户端转发配置。 |
| 参数 | `remote_address`：对端地址。<br>`port`：端口号。<br>`topics`：要转发的话题列表。 默认 `None`。<br>`**kwargs`：附加配置项；一般无需传入。 |
| 返回值 | 返回转发配置对象。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `NetworkBridgeConfig.validate`

| 项目 | 内容 |
|---|---|
| 函数名 | `NetworkBridgeConfig.validate` |
| 函数原型 | `NetworkBridgeConfig.validate() -> None` |
| 功能概述 | 检查转发配置是否完整有效。 |
| 参数 | 无 |
| 返回值 | 无返回值；配置不合法时会提示错误。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `NetworkBridgeConfig.to_yaml`

| 项目 | 内容 |
|---|---|
| 函数名 | `NetworkBridgeConfig.to_yaml` |
| 函数原型 | `NetworkBridgeConfig.to_yaml() -> str` |
| 功能概述 | 生成转发配置文本。 |
| 参数 | 无 |
| 返回值 | 返回配置文本。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `NetworkBridgeConfig.write`

| 项目 | 内容 |
|---|---|
| 函数名 | `NetworkBridgeConfig.write` |
| 函数原型 | `NetworkBridgeConfig.write(path: str | os.PathLike[str]) -> str` |
| 功能概述 | 写入转发配置文件。 |
| 参数 | `path`：要写入的配置文件路径。 |
| 返回值 | 返回本地保存路径。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `NetworkBridgeConfig.start`

| 项目 | 内容 |
|---|---|
| 函数名 | `NetworkBridgeConfig.start` |
| 函数原型 | `NetworkBridgeConfig.start(config_path: str | os.PathLike[str] | None = None, *, node_name: str = 'navsdk_network_bridge', ros2: str = 'ros2', stdout: Any = None, stderr: Any = None, env: dict[str, str] | None = None) -> subprocess.Popen[bytes]` |
| 功能概述 | 启动话题转发进程。 |
| 参数 | `config_path`：配置文件路径；不传时自动使用临时配置。 默认 `None`。<br>`node_name`：节点名称；一般保持默认值。 默认 `'navsdk_network_bridge'`。<br>`ros2`：ros2 命令路径或名称；一般保持默认值。 默认 `'ros2'`。<br>`stdout`：标准输出处理方式；一般无需传入。 默认 `None`。<br>`stderr`：标准错误处理方式；一般无需传入。 默认 `None`。<br>`env`：进程环境变量；一般无需传入。 默认 `None`。 |
| 返回值 | 返回已启动的进程对象。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `network_bridge_command`

| 项目 | 内容 |
|---|---|
| 函数名 | `network_bridge_command` |
| 函数原型 | `network_bridge_command(config_path: str | os.PathLike[str], *, node_name: str = 'navsdk_network_bridge', ros2: str = 'ros2') -> list[str]` |
| 功能概述 | 生成启动话题转发所需的命令参数。 |
| 参数 | `config_path`：转发配置文件路径。<br>`node_name`：节点名称；一般保持默认值。 默认 `'navsdk_network_bridge'`。<br>`ros2`：ros2 命令路径或名称；一般保持默认值。 默认 `'ros2'`。 |
| 返回值 | 返回命令参数列表。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |

### `start_network_bridge`

| 项目 | 内容 |
|---|---|
| 函数名 | `start_network_bridge` |
| 函数原型 | `start_network_bridge(config_path: str | os.PathLike[str], *, node_name: str = 'navsdk_network_bridge', ros2: str = 'ros2', stdout: Any = None, stderr: Any = None, env: dict[str, str] | None = None) -> subprocess.Popen[bytes]` |
| 功能概述 | 根据配置文件启动话题转发进程。 |
| 参数 | `config_path`：转发配置文件路径。<br>`node_name`：节点名称；一般保持默认值。 默认 `'navsdk_network_bridge'`。<br>`ros2`：ros2 命令路径或名称；一般保持默认值。 默认 `'ros2'`。<br>`stdout`：标准输出处理方式；一般无需传入。 默认 `None`。<br>`stderr`：标准错误处理方式；一般无需传入。 默认 `None`。<br>`env`：进程环境变量；一般无需传入。 默认 `None`。 |
| 返回值 | 返回已启动的进程对象。 |
| 备注 | 需要本机 ROS 2 环境和 network_bridge 可用。 |
