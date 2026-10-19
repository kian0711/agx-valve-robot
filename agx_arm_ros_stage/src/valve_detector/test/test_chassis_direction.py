"""Fake HRSNAV transport: never accesses a chassis or ROS."""
import importlib.util
import json
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace as S
import unittest
from unittest.mock import patch

p=Path(__file__).resolve().parents[1]/'valve_detector/chassis_direction.py'
spec=importlib.util.spec_from_file_location('direction_test',p)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class Socket:
    def __init__(self):self.messages=[]
    def send(self,data):self.messages.append(json.loads(data))
    def recv(self):return '{"type":"response","data":{"code":0}}'
    def close(self,**kwargs):pass

class Tests(unittest.TestCase):
    def node(self):return S(chassis=S(client=S(token=__import__('os').environ.get('AGX_PASSWORD', '')),HOST='invalid.test'))
    def test_axes(self):
        self.assertLess(module.velocity({'direction':'right'})['linear']['y'],0)
        self.assertGreater(module.velocity({'direction':'turn_left'})['angular']['z'],0)
    def test_bad_speed(self):
        for value in [float('nan'),float('inf'),1,True,-.1]:
            with self.assertRaises(ValueError):module.velocity({'direction':'forward','linear':value})
    def test_release_before_start(self):
        controller=module.ChassisDirection(self.node())
        controller.command({'action':'stop','client':'a','seq':9})
        with self.assertRaises(ValueError):controller.command({'action':'start','client':'a','seq':9,'direction':'forward'})
    def run_job(self,stop=False,blocked_guard=False):
        controller=module.ChassisDirection(self.node());socket=Socket();count=[0]
        def guard(job):
            count[0]+=1
            if blocked_guard and count[0]>1:job['cancel'].wait(3)
        controller._guard=guard
        with patch.dict(sys.modules,websocket=S(create_connection=lambda *args,**kwargs:socket)):
            controller.command({'action':'start','client':'a','seq':10,'direction':'forward'})
            until=time.monotonic()+1
            while not socket.messages and time.monotonic()<until:time.sleep(.01)
            self.assertTrue(socket.messages)
            # A stale release must not stop a newer press.
            controller.command({'action':'stop','client':'a','seq':9})
            self.assertFalse(controller.job['cancel'].is_set())
            if stop:controller.command({'action':'stop','client':'a','seq':10})
            elif blocked_guard:
                until=time.monotonic()+2.2
                while controller.worker.is_alive() and time.monotonic()<until:
                    controller.command({'action':'pulse','client':'a','seq':10});time.sleep(.1)
            controller.worker.join(timeout=2)
            self.assertFalse(controller.worker.is_alive())
            self.assertEqual(socket.messages[-1],module.ZERO)
        return controller
    def test_release_zero(self):self.run_job(stop=True)
    def test_heartbeat_loss_zero(self):self.run_job()
    def test_slow_health_query_does_not_block_stop(self):
        result=self.run_job(blocked_guard=True)
        self.assertEqual(result.phase,'error')
    def test_other_client_cannot_claim(self):
        controller=module.ChassisDirection(self.node())
        controller.worker=S(is_alive=lambda:True)
        with self.assertRaises(ValueError):controller.command({'action':'start','client':'b','seq':1,'direction':'left'})

if __name__=='__main__':unittest.main()
