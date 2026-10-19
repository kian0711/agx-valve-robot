"""Pure trajectory/guard tests: no ROS, CAN, or robot connection."""
import importlib.util
import json
import math
from pathlib import Path
from types import SimpleNamespace as S
import time
import unittest

path=Path(__file__).resolve().parents[1]/'valve_detector/saved_pose.py'
spec=importlib.util.spec_from_file_location('saved_pose_offline',path)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
TARGET=module.TARGET

def trajectory():
    actual={n:q+.03 for n,q in TARGET.items()}
    def point(values,seconds):return S(positions=values,time_from_start=S(sec=seconds,nanosec=0),velocities=[.03]*7,accelerations=[.01]*7)
    tr=S(joint_names=list(TARGET),points=[point(list(actual.values()),0),point(list(TARGET.values()),1)])
    return tr,actual,{n:(-3,3) for n in TARGET}

class Tests(unittest.TestCase):
    def test_record_matches(self):
        root=Path(__file__).resolve().parents[4]
        record=json.loads((root/'records/位置2.json').read_text(encoding='utf-8'))
        self.assertEqual(TARGET,dict(zip(record['joint_names'],record['joint_rad'])))
    def test_good_path_slowed(self):
        tr,actual,limits=trajectory();_,seconds,scale=module.validate_path(tr,TARGET,actual,limits)
        self.assertGreaterEqual(seconds*scale,4)
    def test_wrong_endpoint_rejected(self):
        tr,actual,limits=trajectory();tr.points[-1].positions[3]+=.05
        with self.assertRaises(ValueError):module.validate_path(tr,TARGET,actual,limits)
    def test_limit_violation_rejected(self):
        tr,actual,limits=trajectory();tr.points[0].positions[0]=4
        with self.assertRaises(ValueError):module.validate_path(tr,TARGET,actual,limits)
    def test_start_drift_rejected(self):
        tr,actual,limits=trajectory();actual['joint2']+=.03
        with self.assertRaises(ValueError):module.validate_path(tr,TARGET,actual,limits)
    def test_bad_time_rejected(self):
        tr,actual,limits=trajectory();tr.points[-1].time_from_start.sec=0
        with self.assertRaises(ValueError):module.validate_path(tr,TARGET,actual,limits)
    def test_late_plan_cannot_execute(self):
        node=S(operation_generation=4,saved_pose_active=False,busy=None)
        module.SavedPoseControl.saved_pose_planned(node,None,3,1,{})
    def test_deadman_stops(self):
        stops=[];node=S(saved_pose_active=True,saved_pose_heartbeat_at=time.monotonic()-2,
            saved_pose_deadline=time.monotonic()+30,_stop=stops.append)
        module.SavedPoseControl.tick_saved_pose(node)
        self.assertEqual(len(stops),1)
    def test_fault_stops(self):
        now=time.monotonic();stops=[]
        node=S(saved_pose_active=True,saved_pose_heartbeat_at=now,saved_pose_deadline=now+30,
            joints_at=now,status_at=now,tcp_at=now,status=S(err_status=1,ctrl_mode=1,communication_status_joint=[]),_stop=stops.append)
        module.SavedPoseControl.tick_saved_pose(node)
        self.assertEqual(len(stops),1)

if __name__=='__main__':unittest.main()
