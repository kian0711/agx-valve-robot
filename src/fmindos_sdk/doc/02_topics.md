# 02 ROS 2 话题订阅与转发

说明：这些函数让客户直接订阅机器人话题数据，或把收到的数据交给自己的回调函数处理。

### `NavClient.get_topic_message`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.get_topic_message` |
| 函数原型 | `NavClient.get_topic_message(topic: str, message_type: str | None = None, *, timeout: float | None = 5.0, raw: bool = False, throttle_rate: int | None = None, queue_length: int | None = None, compression: str | None = None, fragment_size: int | None = None, rosbridge_url: str | None = None) -> Any` |
| 功能概述 | 订阅一个 ROS 2 话题并返回收到的第一条消息。 |
| 参数 | `topic`：话题名称，例如 /bms_soc。<br>`message_type`：话题消息类型；可不传，由系统按默认方式处理。 默认 `None`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `5.0`。<br>`raw`：是否返回完整消息；默认只返回消息内容。 默认 `False`。<br>`throttle_rate`：消息限速，单位毫秒；不传表示不限速。 默认 `None`。<br>`queue_length`：订阅队列长度；不传使用默认值。 默认 `None`。<br>`compression`：消息压缩方式；一般无需传入。 默认 `None`。<br>`fragment_size`：分片大小；一般无需传入。 默认 `None`。<br>`rosbridge_url`：自定义话题连接地址；一般无需传入。 默认 `None`。 |
| 返回值 | 返回一条话题数据。 |
| 备注 | 需要先登录；机器人端话题服务可用时才能收到数据。 |

### `NavClient.get_topic_messages`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.get_topic_messages` |
| 函数原型 | `NavClient.get_topic_messages(topic: str, message_type: str | None = None, *, count: int = 1, timeout: float | None = 5.0, raw: bool = False, throttle_rate: int | None = None, queue_length: int | None = None, compression: str | None = None, fragment_size: int | None = None, rosbridge_url: str | None = None) -> list[Any]` |
| 功能概述 | 订阅一个 ROS 2 话题并返回指定数量的消息。 |
| 参数 | `topic`：话题名称，例如 /bms_soc。<br>`message_type`：话题消息类型；可不传，由系统按默认方式处理。 默认 `None`。<br>`count`：接收数量；不传表示持续接收。 默认 `1`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `5.0`。<br>`raw`：是否返回完整消息；默认只返回消息内容。 默认 `False`。<br>`throttle_rate`：消息限速，单位毫秒；不传表示不限速。 默认 `None`。<br>`queue_length`：订阅队列长度；不传使用默认值。 默认 `None`。<br>`compression`：消息压缩方式；一般无需传入。 默认 `None`。<br>`fragment_size`：分片大小；一般无需传入。 默认 `None`。<br>`rosbridge_url`：自定义话题连接地址；一般无需传入。 默认 `None`。 |
| 返回值 | 返回话题数据列表。 |
| 备注 | 需要先登录；机器人端话题服务可用时才能收到数据。 |

### `NavClient.topic_messages`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.topic_messages` |
| 函数原型 | `NavClient.topic_messages(topic: str, message_type: str | None = None, *, count: int | None = None, timeout: float | None = None, raw: bool = False, throttle_rate: int | None = None, queue_length: int | None = None, compression: str | None = None, fragment_size: int | None = None, rosbridge_url: str | None = None) -> Iterator[Any]` |
| 功能概述 | 持续订阅一个 ROS 2 话题，按迭代方式读取消息。 |
| 参数 | `topic`：话题名称，例如 /bms_soc。<br>`message_type`：话题消息类型；可不传，由系统按默认方式处理。 默认 `None`。<br>`count`：接收数量；不传表示持续接收。 默认 `None`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。<br>`raw`：是否返回完整消息；默认只返回消息内容。 默认 `False`。<br>`throttle_rate`：消息限速，单位毫秒；不传表示不限速。 默认 `None`。<br>`queue_length`：订阅队列长度；不传使用默认值。 默认 `None`。<br>`compression`：消息压缩方式；一般无需传入。 默认 `None`。<br>`fragment_size`：分片大小；一般无需传入。 默认 `None`。<br>`rosbridge_url`：自定义话题连接地址；一般无需传入。 默认 `None`。 |
| 返回值 | 返回可迭代对象，可逐条读取话题数据。 |
| 备注 | 需要先登录；机器人端话题服务可用时才能收到数据。 |

### `NavClient.subscribe_topic`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.subscribe_topic` |
| 函数原型 | `NavClient.subscribe_topic(topic: str, message_type: str | None = None, *, callback: Callable[[Any], Any] | None = None, count: int | None = None, timeout: float | None = None, raw: bool = False, throttle_rate: int | None = None, queue_length: int | None = None, compression: str | None = None, fragment_size: int | None = None, rosbridge_url: str | None = None) -> Iterator[Any] | int` |
| 功能概述 | 订阅一个 ROS 2 话题；可直接迭代，也可通过回调处理消息。 |
| 参数 | `topic`：话题名称，例如 /bms_soc。<br>`message_type`：话题消息类型；可不传，由系统按默认方式处理。 默认 `None`。<br>`callback`：收到消息时调用的函数，函数参数为一条话题数据。 默认 `None`。<br>`count`：接收数量；不传表示持续接收。 默认 `None`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。<br>`raw`：是否返回完整消息；默认只返回消息内容。 默认 `False`。<br>`throttle_rate`：消息限速，单位毫秒；不传表示不限速。 默认 `None`。<br>`queue_length`：订阅队列长度；不传使用默认值。 默认 `None`。<br>`compression`：消息压缩方式；一般无需传入。 默认 `None`。<br>`fragment_size`：分片大小；一般无需传入。 默认 `None`。<br>`rosbridge_url`：自定义话题连接地址；一般无需传入。 默认 `None`。 |
| 返回值 | 未传 `callback` 时返回可迭代对象；传入 `callback` 时返回已处理的消息数量。 |
| 备注 | 需要先登录；机器人端话题服务可用时才能收到数据。 |

### `NavClient.forward_topic`

| 项目 | 内容 |
|---|---|
| 函数名 | `NavClient.forward_topic` |
| 函数原型 | `NavClient.forward_topic(topic: str, callback: Callable[[Any], Any], message_type: str | None = None, *, count: int | None = None, timeout: float | None = None, raw: bool = False, throttle_rate: int | None = None, queue_length: int | None = None, compression: str | None = None, fragment_size: int | None = None, rosbridge_url: str | None = None) -> int` |
| 功能概述 | 订阅一个 ROS 2 话题，并把每条消息转交给用户提供的回调函数。 |
| 参数 | `topic`：话题名称，例如 /bms_soc。<br>`callback`：收到消息时调用的函数，函数参数为一条话题数据。<br>`message_type`：话题消息类型；可不传，由系统按默认方式处理。 默认 `None`。<br>`count`：接收数量；不传表示持续接收。 默认 `None`。<br>`timeout`：超时时间，单位秒；不传则使用默认值。 默认 `None`。<br>`raw`：是否返回完整消息；默认只返回消息内容。 默认 `False`。<br>`throttle_rate`：消息限速，单位毫秒；不传表示不限速。 默认 `None`。<br>`queue_length`：订阅队列长度；不传使用默认值。 默认 `None`。<br>`compression`：消息压缩方式；一般无需传入。 默认 `None`。<br>`fragment_size`：分片大小；一般无需传入。 默认 `None`。<br>`rosbridge_url`：自定义话题连接地址；一般无需传入。 默认 `None`。 |
| 返回值 | 返回已转发的消息数量。 |
| 备注 | 需要先登录；机器人端话题服务可用时才能收到数据。 |
