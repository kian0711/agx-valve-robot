"""Read-only ROS visualizer, sent as transient source on its own SSH channel."""
import base64
import json
import queue
import sys
import threading
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, qos_profile_sensor_data
from std_msgs.msg import String
from sensor_msgs.msg import Image, CompressedImage
from moveit_msgs.msg import DisplayTrajectory
from rcl_interfaces.srv import GetParameters

OUTPUT_LOCK = threading.Lock()


def emit(data):
    with OUTPUT_LOCK:
        print(json.dumps(data,ensure_ascii=False,separators=(",",":")),flush=True)


def raw_image(msg, np, cv2):
    """Respect row padding, channel order and endianness."""
    kinds = {"rgb8":("u1",3),"bgr8":("u1",3),"rgba8":("u1",4),"bgra8":("u1",4),
             "mono8":("u1",1),"8UC1":("u1",1),"16UC1":("u2",1),"mono16":("u2",1),"32FC1":("f4",1)}
    if msg.encoding not in kinds:
        raise ValueError("不支持图像编码 " + msg.encoding)
    dtype, channels = kinds[msg.encoding]
    dt = np.dtype((">" if msg.is_bigendian else "<") + dtype)
    required = msg.width * channels * dt.itemsize
    if msg.step < required or len(msg.data) < msg.height * msg.step:
        raise ValueError("图像行长度无效")
    rows = np.frombuffer(msg.data,dtype=np.uint8,count=msg.height*msg.step).reshape(msg.height,msg.step)
    arr = rows[:,:required].copy().view(dt).reshape(msg.height,msg.width,channels)
    if channels == 1:
        arr = arr[:,:,0]
        if dt.itemsize > 1:
            metres = arr.astype(np.float32) * (0.001 if msg.encoding != "32FC1" else 1.0)
            valid = np.isfinite(metres) & (metres > 0)
            metres = np.nan_to_num(metres,nan=0,posinf=0,neginf=0)
            grey = np.clip((metres-0.2)/2.8*255,0,255).astype(np.uint8)
            arr = cv2.applyColorMap(grey,cv2.COLORMAP_TURBO)
            arr[~valid] = 0
    elif msg.encoding == "rgb8":
        arr = cv2.cvtColor(arr,cv2.COLOR_RGB2BGR)
    elif msg.encoding == "rgba8":
        arr = cv2.cvtColor(arr,cv2.COLOR_RGBA2BGR)
    elif msg.encoding == "bgra8":
        arr = cv2.cvtColor(arr,cv2.COLOR_BGRA2BGR)
    return arr


class MediaNode(Node):
    def __init__(self):
        super().__init__("nero_web_readonly_media")
        self.topics = {}
        self.selected = ""
        self.image_subscription = None
        self.frames = queue.Queue(maxsize=1)
        self.last_image_at = 0.0
        self.have_model = False
        self.parameter_pending = False
        self.model_attempt = 0
        self.clients = [self.create_client(GetParameters,name+"/get_parameters")
                        for name in ("move_group","robot_state_publisher")]
        latched = QoSProfile(depth=1,reliability=ReliabilityPolicy.RELIABLE,
                             durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String,"robot_description",self.on_model,latched)
        self.create_subscription(DisplayTrajectory,"display_planned_path",self.on_trajectory,10)
        self.create_timer(4.0,self.discover)
        self.create_timer(3.0,self.request_model)
        self.running = True
        threading.Thread(target=self.encode_images,daemon=True).start()
        self.discover()

    def on_model(self,msg):
        if msg.data and len(msg.data)<2_000_000:
            self.have_model = True
            emit({"type":"robot_model","xml":msg.data,"source":"远端实时 robot_description"})

    def request_model(self):
        if self.have_model or self.parameter_pending:
            return
        self.model_attempt += 1
        client = self.clients[self.model_attempt % len(self.clients)]
        if not client.service_is_ready():
            return
        self.parameter_pending = True
        future = client.call_async(GetParameters.Request(names=["robot_description"]))
        def done(result):
            self.parameter_pending = False
            try:
                values = result.result().values
                if values and values[0].string_value:
                    self.on_model(String(data=values[0].string_value))
            except Exception:
                pass
        future.add_done_callback(done)

    def discover(self):
        found = {}
        for name, kinds in self.get_topic_names_and_types():
            for kind in kinds:
                if kind in ("sensor_msgs/msg/Image","sensor_msgs/msg/CompressedImage"):
                    found[name] = kind
        if found != self.topics:
            self.topics = found
            emit({"type":"topics","topics":[{"name":n,"type":t} for n,t in sorted(found.items())]})
        if not self.selected and found:
            names = sorted(found,key=lambda n:("color" not in n and "rgb" not in n,"compressed" not in n,n))
            self.select(names[0])
        elif not found:
            emit({"type":"camera_status","message":"没有发现 Image / CompressedImage 话题；请启动相机驱动"})

    def select(self, topic):
        if topic not in self.topics:
            emit({"type":"camera_status","message":"选择的话题不存在"})
            return
        if self.image_subscription:
            self.destroy_subscription(self.image_subscription)
        self.selected = topic
        kind = self.topics[topic]
        msg_type = CompressedImage if kind.endswith("CompressedImage") else Image
        self.image_subscription = self.create_subscription(msg_type,topic,
            lambda msg:self.on_image(msg,topic,kind),qos_profile_sensor_data)
        emit({"type":"camera_status","topic":topic,"message":"等待图像；最多 4 FPS，最大 640×480"})

    def on_image(self, msg, topic, kind):
        now = time.monotonic()
        if now-self.last_image_at < 0.25 or len(msg.data)>32_000_000:
            return
        self.last_image_at = now
        try:
            self.frames.put_nowait((msg,topic,kind))
        except queue.Full:
            pass

    def encode_images(self):
        try:
            import cv2
            import numpy as np
        except ImportError as exc:
            emit({"type":"error","message":"相机预览需要远端 OpenCV / NumPy："+str(exc)})
            return
        last_error = 0.0
        while self.running:
            try:
                msg,topic,kind = self.frames.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                if topic != self.selected:
                    continue
                if kind.endswith("CompressedImage"):
                    if "compressedDepth" in msg.format:
                        raise ValueError("请选择原始深度图像话题")
                    arr = cv2.imdecode(np.frombuffer(msg.data,dtype=np.uint8),cv2.IMREAD_COLOR)
                    if arr is None:
                        raise ValueError("无法解码压缩图像")
                else:
                    arr = raw_image(msg,np,cv2)
                height,width = arr.shape[:2]
                ratio = min(1.0,640/width,480/height)
                if ratio < 1:
                    arr = cv2.resize(arr,(round(width*ratio),round(height*ratio)))
                ok,data = cv2.imencode(".jpg",arr,[cv2.IMWRITE_JPEG_QUALITY,65])
                if not ok or len(data)>900_000:
                    continue
                emit({"type":"frame","topic":topic,"width":arr.shape[1],"height":arr.shape[0],
                      "jpeg":base64.b64encode(data).decode("ascii")})
            except Exception as exc:
                if time.monotonic()-last_error>3:
                    emit({"type":"camera_status","topic":topic,"message":str(exc)})
                    last_error=time.monotonic()

    def on_trajectory(self,msg):
        points=[]; names=[]; offset=0.0
        for trajectory in msg.trajectory:
            jt=trajectory.joint_trajectory
            if not jt.points:
                continue
            if names and names != list(jt.joint_names):
                break
            names=list(jt.joint_names)
            for point in jt.points:
                points.append({"t":offset+point.time_from_start.sec+point.time_from_start.nanosec/1e9,
                               "q":list(point.positions)})
            offset=points[-1]["t"]
        if not points or len(names)>30:
            return
        stride=max(1,(len(points)+298)//299)
        sampled=points[::stride]
        if sampled[-1] is not points[-1]: sampled.append(points[-1])
        start=msg.trajectory_start.joint_state
        emit({"type":"trajectory","names":names,"points":sampled,
              "start":dict(zip(start.name,start.position)),"model_id":msg.model_id,
              "source":"MoveIt /display_planned_path"})


def main():
    rclpy.init()
    node=MediaNode()
    inbox=queue.Queue()
    def reader():
        for line in sys.stdin:
            try: inbox.put(json.loads(line))
            except ValueError: pass
        inbox.put({"cmd":"shutdown"})
    threading.Thread(target=reader,daemon=True).start()
    try:
        while node.running and rclpy.ok():
            rclpy.spin_once(node,timeout_sec=0.05)
            while not inbox.empty():
                command=inbox.get_nowait()
                if command.get("cmd")=="shutdown": node.running=False
                elif command.get("cmd")=="rescan": node.discover(); node.request_model()
                elif command.get("cmd")=="camera_select": node.select(command.get("topic",""))
    finally:
        node.running=False
        node.destroy_node(); rclpy.shutdown()


if __name__=="__main__": main()
