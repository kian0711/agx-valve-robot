import json
import websocket


WS_URL = "ws://192.168.123.100:8888/api/rt"

subscribe_msg = {
    "op": "subscribe",
    "topic": "/cmd_vel_raw",
    "type": "geometry_msgs/msg/Twist",
    "queue_length": 1
}


def on_open(ws):
    print("WebSocket 已连接")
    ws.send(json.dumps(subscribe_msg))
    print("已发送订阅消息：")
    print(json.dumps(subscribe_msg, ensure_ascii=False, indent=2))


def on_message(ws, message):
    print("收到消息：")
    try:
        data = json.loads(message)
        print(json.dumps(data, ensure_ascii=False, indent=2))
    except Exception:
        print(message)


def on_error(ws, error):
    print("发生错误：", error)


def on_close(ws, close_status_code, close_msg):
    print(f"连接关闭，code={close_status_code}, msg={close_msg}")


if __name__ == "__main__":
    ws = websocket.WebSocketApp(
        WS_URL,
        on_open=on_open,
        on_message=on_message,
        on_error=on_error,
        on_close=on_close
    )

    ws.run_forever()
