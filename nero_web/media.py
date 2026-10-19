"""Read-only visualization channel, isolated from control SSH traffic."""
import base64
import copy
import hashlib
import math
from pathlib import Path
import queue
import time
import xml.etree.ElementTree as ET

from app import SSHBridge

ROOT = Path(__file__).resolve().parent
PACKAGES = {
    "agx_arm_description": ROOT.parent / "agx_arm_ros_stage/src/agx_arm_description",
    "nero_gripper_moveit_config": ROOT.parent / "nero_gripper_moveit_config",
}


def vector(text, default):
    values = [float(v) for v in text.split()] if text else list(default)
    if len(values) != len(default) or not all(math.isfinite(v) for v in values):
        raise ValueError("Invalid URDF vector")
    return values


class RobotModel:
    def __init__(self):
        self.assets = {}

    def mesh(self, filename):
        if not filename.startswith("package://"):
            return None
        parts = filename[len("package://"):].split("/", 1)
        if len(parts) != 2 or parts[0] not in PACKAGES:
            return None
        base = PACKAGES[parts[0]].resolve()
        path = (base / parts[1]).resolve()
        if not path.is_relative_to(base):
            return None
        if path.suffix.lower() == ".dae":
            path = Path(str(path).replace("\\dae\\", "\\").replace("/dae/", "/")).with_suffix(".stl")
        if path.suffix.lower() != ".stl" or not path.is_file() or path.stat().st_size > 20_000_000:
            return None
        token = hashlib.sha256(str(path).encode()).hexdigest()[:24]
        self.assets[token] = path
        return "/mesh/" + token + ".stl"

    def parse(self, xml, source):
        if len(xml) > 2_000_000 or "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
            raise ValueError("Unsupported robot description")
        root = ET.fromstring(xml)
        if root.tag != "robot" or len(root.findall("link")) > 150:
            raise ValueError("Invalid robot model")
        self.assets = {}
        links, joints = [], []
        for link in root.findall("link"):
            visuals = []
            for visual in link.findall("visual")[:8]:
                origin = visual.find("origin")
                geometry = visual.find("geometry")
                if geometry is None:
                    continue
                spec = {"xyz": vector(origin.get("xyz") if origin is not None else None, [0,0,0]),
                        "rpy": vector(origin.get("rpy") if origin is not None else None, [0,0,0])}
                mesh = geometry.find("mesh")
                if mesh is not None:
                    spec.update(kind="mesh", url=self.mesh(mesh.get("filename", "")),
                                scale=vector(mesh.get("scale"), [1,1,1]))
                elif geometry.find("box") is not None:
                    spec.update(kind="box", size=vector(geometry.find("box").get("size"), [0.03]*3))
                elif geometry.find("cylinder") is not None:
                    shape = geometry.find("cylinder")
                    spec.update(kind="cylinder", radius=float(shape.get("radius")), length=float(shape.get("length")))
                elif geometry.find("sphere") is not None:
                    spec.update(kind="sphere", radius=float(geometry.find("sphere").get("radius")))
                else:
                    continue
                visuals.append(spec)
            links.append({"name":link.get("name"), "visuals":visuals})
        names = {link["name"] for link in links}
        for joint in root.findall("joint"):
            parent, child = joint.find("parent"), joint.find("child")
            if parent is None or child is None or parent.get("link") not in names or child.get("link") not in names:
                continue
            origin, axis, mimic = joint.find("origin"), joint.find("axis"), joint.find("mimic")
            joints.append({"name":joint.get("name"),"type":joint.get("type"),
                           "parent":parent.get("link"),"child":child.get("link"),
                           "xyz":vector(origin.get("xyz") if origin is not None else None,[0,0,0]),
                           "rpy":vector(origin.get("rpy") if origin is not None else None,[0,0,0]),
                           "axis":vector(axis.get("xyz") if axis is not None else None,[1,0,0]),
                           "mimic":({"joint":mimic.get("joint"),"multiplier":float(mimic.get("multiplier",1)),
                                     "offset":float(mimic.get("offset",0))} if mimic is not None else None)})
        return {"name":root.get("name","Nero"),"source":source,"links":links,"joints":joints,
                "missing_meshes":sum(v.get("kind")=="mesh" and not v.get("url") for l in links for v in l["visuals"])}

    def local(self):
        base = PACKAGES["agx_arm_description"] / "agx_arm_urdf/nero/urdf"
        root = ET.parse(base / "nero_description.urdf").getroot()
        for filename in ("nero_with_gripper_flange_description.xacro", "nero_with_gripper_description.xacro"):
            for element in ET.parse(base / filename).getroot():
                if element.tag in ("link", "joint"):
                    root.append(copy.deepcopy(element))
        ET.SubElement(root,"link",name="tcp_link")
        joint = ET.SubElement(root,"joint",name="tcp_joint",type="fixed")
        ET.SubElement(joint,"parent",link="link7"); ET.SubElement(joint,"child",link="tcp_link")
        return self.parse(ET.tostring(root,encoding="unicode"),"本地 Nero + AGX 夹爪模型；实时模型未验证")


class MediaRelay:
    def __init__(self):
        self.parser = RobotModel()
        self.model = self.parser.local()
        self.model_revision = 1
        self.events = queue.Queue(maxsize=8)
        self.bridge = None
        self.mode = "offline"
        self.topics = []
        self.topic = ""
        self.status = "相机未连接"
        self.frame = None
        self.frame_at = 0.0
        self.frame_id = 0
        self.frame_size = [0,0]
        self.trajectory = None
        self.trajectory_id = 0
        self.trajectory_at = 0.0

    def start(self, mode, host="", user="", workspace=""):
        self.close()
        self.mode = mode
        if mode == "real":
            self.bridge = SSHBridge(self.events, source_path=ROOT / "media_bridge.py")
            self.bridge.start(host,user,workspace)
            self.status = "正在发现相机话题…"
        elif mode == "demo":
            self.status = "演示图案，非相机画面"
            self.trajectory_id += 1
            self.trajectory_at = time.monotonic()
            self.trajectory = {"names":[f"joint{i}" for i in range(1,8)],
                               "start":{},"points":[{"t":i/10,"q":[0.4*math.sin(i/60),0.5*math.sin(i/45),0,0.5*math.sin(i/45),0,0,0]} for i in range(61)],
                               "source":"演示轨迹（未发送给机器人）","model_id":"nero"}

    def close(self):
        if self.bridge:
            self.bridge.close()
        self.bridge = None
        self.events = queue.Queue(maxsize=8)
        self.mode = "offline"
        self.frame = None
        self.frame_at = 0.0
        self.topics = []
        self.topic = ""
        self.status = "相机未连接"
        self.trajectory = None
        self.trajectory_id += 1
        self.model = self.parser.local()
        self.model_revision += 1

    def select(self, topic):
        if self.mode != "real" or not self.bridge:
            raise ValueError("请先连接真实设备")
        if topic not in {item["name"] for item in self.topics}:
            raise ValueError("请选择实际发现的图像话题")
        self.frame = None
        self.frame_at = 0
        self.topic = topic
        self.status = "等待所选话题图像…"
        self.bridge.send({"cmd":"camera_select","topic":topic})

    def rescan(self):
        if self.bridge:
            self.bridge.send({"cmd":"rescan"})

    def drain(self):
        while not self.events.empty():
            event = self.events.get_nowait()
            kind = event.get("type")
            if kind == "topics":
                self.topics = event.get("topics",[])
            elif kind == "camera_status":
                self.topic, self.status = event.get("topic",self.topic), event.get("message","")
            elif kind == "frame":
                if event.get("topic") != self.topic:
                    continue
                encoded = event.get("jpeg","")
                if len(encoded) > 1_500_000:
                    continue
                frame = base64.b64decode(encoded,validate=True)
                if not frame.startswith(b"\xff\xd8"):
                    continue
                self.frame = frame; self.frame_at = time.monotonic(); self.frame_id += 1
                self.frame_size = [event.get("width",0),event.get("height",0)]
                self.status = "实时画面"
            elif kind == "robot_model":
                try:
                    self.model = self.parser.parse(event["xml"],event.get("source","远端 robot_description"))
                    self.model_revision += 1
                except (ValueError, ET.ParseError):
                    self.status = "远端模型无效，保留本地参考模型"
            elif kind == "trajectory":
                points = event.get("points",[])
                if 0 < len(points) <= 400:
                    self.trajectory = event
                    self.trajectory_id += 1
                    self.trajectory_at = time.monotonic()
            elif kind in ("error","log","disconnected"):
                self.status = event.get("message","可视化 SSH 通道已断开")
                if kind == "disconnected":
                    self.frame = None

    def state(self):
        age = time.monotonic() - self.frame_at if self.frame_at else None
        return {"mode":self.mode,"topics":self.topics,"topic":self.topic,"status":self.status,
                "frame_id":self.frame_id,"frame_age_ms":round(age*1000) if age is not None else None,
                "frame_fresh":self.frame is not None and age < 2.0,"size":self.frame_size,
                "model_revision":self.model_revision,"model_source":self.model["source"],
                "trajectory_id":self.trajectory_id,
                "trajectory_age_s":round(time.monotonic()-self.trajectory_at,1) if self.trajectory else None}

    def camera(self):
        if self.mode == "demo":
            text = time.strftime("%H:%M:%S")
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400"><rect width="640" height="400" fill="#172c34"/><path d="M0 320L320 140L640 320M0 360L320 180L640 360" fill="none" stroke="#385862"/><rect x="270" y="180" width="100" height="100" rx="8" fill="#68b698"/><text x="28" y="42" fill="#efcd82" font-size="20">DEMO — NO CAMERA</text><text x="28" y="372" fill="#a1bcc5" font-size="16">{text} / SIMULATED TEST PATTERN</text></svg>'
            return svg.encode(),"image/svg+xml"
        if not self.frame or time.monotonic()-self.frame_at > 2:
            return None,"image/jpeg"
        return self.frame,"image/jpeg"
