import ast
import base64
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from server import Console
from media import MediaRelay, RobotModel, PACKAGES
from test_server import HttpTests


class ModelTests(unittest.TestCase):
    def test_local_robot_includes_seven_joints_and_gripper(self):
        parser=RobotModel(); model=parser.local()
        names={j["name"] for j in model["joints"]}
        self.assertTrue({f"joint{i}" for i in range(1,8)} <= names)
        self.assertIn("tcp_joint",names); self.assertIn("gripper_joint1",names)
        self.assertEqual(model["missing_meshes"],0)
        self.assertGreater(len(parser.assets),8)

    def test_mesh_cannot_escape_package(self):
        parser=RobotModel()
        self.assertIsNone(parser.mesh("package://agx_arm_description/../../server.py"))
        self.assertIsNone(parser.mesh("file:///C:/Users/private.stl"))
        self.assertIsNone(parser.mesh("https://example.com/model.stl"))

    def test_entities_are_rejected(self):
        with self.assertRaises(ValueError):
            RobotModel().parse('<!DOCTYPE robot [<!ENTITY x SYSTEM "file:///etc/passwd">]><robot/>','test')


class MediaTests(unittest.TestCase):
    def test_stale_and_wrong_topic_frames_are_not_live(self):
        relay=MediaRelay();relay.mode="real";relay.topic="/camera/color/image_raw"
        data=base64.b64encode(b"\xff\xd8test").decode()
        relay.events.put({"type":"frame","topic":"/old","jpeg":data});relay.drain()
        self.assertIsNone(relay.frame)
        relay.events.put({"type":"frame","topic":relay.topic,"jpeg":data,"width":10,"height":10});relay.drain()
        self.assertTrue(relay.state()["frame_fresh"])
        relay.frame_at-=3
        self.assertFalse(relay.state()["frame_fresh"]);self.assertIsNone(relay.camera()[0])

    def test_demo_camera_is_explicitly_simulated(self):
        relay=MediaRelay();relay.start("demo")
        data,mime=relay.camera()
        self.assertIn(b"NO CAMERA",data);self.assertEqual(mime,"image/svg+xml")
        relay.close();self.assertIsNone(relay.camera()[0])

    def test_media_failure_does_not_disconnect_control(self):
        console=Console(background=False);console.connect("x",{"mode":"demo"})
        console.media.events.put({"type":"error","message":"camera unavailable"})
        console.tick()
        self.assertTrue(console.connected);self.assertIn("camera unavailable",console.media.status)


class MediaHttpTests(HttpTests):
    def test_media_requires_authentication(self):
        for path in ("/api/media","/api/camera","/api/model","/api/trajectory","/mesh/test.stl"):
            self.assertEqual(self.request(path)[0],403)

    def test_vendor_files_have_resolvable_imports(self):
        status,data=self.request("/vendor/OrbitControls.js")
        self.assertEqual(status,200)
        self.assertIn(b"from '/vendor/three.module.js'",data)
        self.assertEqual(self.request("/vendor/../../server.py")[0],404)


class ImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import numpy as np
        except ImportError:
            raise unittest.SkipTest("NumPy unavailable for image parser test")
        cls.np=np
        tree=ast.parse(Path("media_bridge.py").read_text(encoding="utf-8"))
        fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="raw_image")
        ns={};exec(compile(ast.Module(body=[fn],type_ignores=[]),"media_bridge.py","exec"),ns)
        cls.decode=staticmethod(ns["raw_image"])

    def test_rgb_padding_is_removed_and_channels_swapped(self):
        msg=SimpleNamespace(encoding="rgb8",width=2,height=1,step=8,is_bigendian=False,
                            data=bytes([1,2,3,4,5,6,99,99]))
        cv=SimpleNamespace(COLOR_RGB2BGR=1,cvtColor=lambda a,_:a[:,:,::-1])
        result=self.decode(msg,self.np,cv)
        self.assertEqual(result.tolist(),[[[3,2,1],[6,5,4]]])

    def test_depth_endian_and_invalid_samples(self):
        msg=SimpleNamespace(encoding="16UC1",width=2,height=1,step=4,is_bigendian=True,
                            data=bytes([0,0,3,232]))
        cv=SimpleNamespace(COLORMAP_TURBO=1,applyColorMap=lambda a,_:self.np.stack([a,a,a],axis=-1))
        result=self.decode(msg,self.np,cv)
        self.assertEqual(result[0,0].tolist(),[0,0,0]);self.assertGreater(int(result[0,1,0]),0)

    def test_bad_row_stride_is_rejected(self):
        msg=SimpleNamespace(encoding="rgb8",width=2,height=1,step=2,is_bigendian=False,data=b"00")
        with self.assertRaises(ValueError):self.decode(msg,self.np,None)


if __name__=="__main__":unittest.main()
