import unittest
import cv2
import numpy as np
from valve_detector.detector import detect_valves,ValveTracker,_handwheel_structure

class TestDetector(unittest.TestCase):
    def wheel(self):
        im=np.full((480,640,3),160,dtype=np.uint8)
        cv2.circle(im,(320,240),125,(30,30,180),-1)
        cv2.circle(im,(320,240),80,(40,40,40),12)
        for angle in (0,120,240):
            a=np.deg2rad(angle);p=(int(320+76*np.cos(a)),int(240+76*np.sin(a)))
            cv2.line(im,(320,240),p,(40,40,40),22)
        cv2.circle(im,(320,240),24,(200,200,200),-1)
        return im
    def test_plain_circle_is_not_a_valve(self):
        im=np.zeros((480,640,3),dtype=np.uint8);cv2.circle(im,(320,240),80,(180,180,180),5)
        self.assertEqual(detect_valves(im,30,160,.3),[])
    def test_spoked_handwheel_on_red_body(self):
        self.assertTrue(_handwheel_structure(self.wheel(),320,240,80))
    def test_wrong_color_fails_closed(self):
        im=self.wheel();im=im[:,:,[2,1,0]].copy()
        self.assertEqual(detect_valves(im,35,160,.65),[])
    def test_tracker_does_not_keep_wrong_motor_track(self):
        tr=ValveTracker();im=np.zeros((480,640,3),dtype=np.uint8)
        cv2.circle(im,(375,375),42,(180,180,180),5)
        for t in (1,1.2,1.4):self.assertEqual(tr.update(im,t),[])
    def test现场手轮与电机(self):
        from pathlib import Path
        im=cv2.imread(str(Path(__file__).with_name('valve_scene_regression.jpg')))
        self.assertIsNotNone(im)
        for alpha in (.8,1.,1.15):
            ds=detect_valves(cv2.convertScaleAbs(im,alpha=alpha),35,160,.65)
            if alpha==1.:self.assertEqual(len(ds),1)
            if not ds:continue  # Poor illumination may abstain, never choose a motor.
            cx=ds[0].x+ds[0].width/2;cy=ds[0].y+ds[0].height/2
            self.assertLess(abs(cx-305),12);self.assertLess(abs(cy-137),12)
        self.assertEqual(detect_valves(im[250:],35,160,.65),[])
    def test_shifted_hough_center(self):
        from pathlib import Path
        im=cv2.imread(str(Path(__file__).with_name('valve_scene_offset.jpg')))
        self.assertIsNotNone(im)
        ds=detect_valves(im,35,160,.65)
        self.assertEqual(len(ds),1)
        self.assertLess(abs(ds[0].x+ds[0].width/2-306),10)
        self.assertLess(abs(ds[0].y+ds[0].height/2-98),10)
        self.assertEqual(detect_valves(im[220:],35,160,.65),[])
if __name__=='__main__':unittest.main()


