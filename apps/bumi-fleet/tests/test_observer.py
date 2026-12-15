import io
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import subprocess

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bumi_observer
from links import Observer, LinkPool
from sdk_catalog import COMMANDS, PREVIEW


def packet(nonce,age=0):
    return json.dumps(dict(nonce=nonce,age=age,commands=COMMANDS,seq=3,code='A',
                           sample=dict(workmode=2,motors=[],bms=dict(battery_soc=85))))


class ObservationTests(unittest.TestCase):
    def test_sdk_callback_and_no_publish(self):
        status=NS(workmode=1,imu_data=NS(ori=[0,0,0,1],angular_vel=[0]*3,linear_acc=[0]*3),
                  motor_data=[NS(motor_id=2,error=3,temperature=32,pos=0,vel=0,tau=0)],
                  bms_data=NS(battery_soc=82,battery_alarm=0,battery_temp=24,battery_soh=95))
        ctrl=NS(init=lambda:True,subscribe_robot_hardware_status=lambda fn:fn(status))
        sdk=NS(HighController=NS(instance=lambda:ctrl),ControlCmd=NS(__members__=COMMANDS))
        sink=io.StringIO()
        bumi_observer.serve(sdk,'A',[json.dumps(dict(op='sample',code='A',nonce='hello'))],sink)
        link=Observer('bumi-01','A','192.0.2.1')
        link.record(sink.getvalue(),'hello',0.025)
        self.assertEqual(link.snapshot()['latency'],25)
        self.assertEqual(link.snapshot()['battery'],82)
        self.assertTrue(link.snapshot()['dds'])
        self.assertTrue(set(PREVIEW)<=set(link.snapshot()['commands']))
        self.assertEqual(json.loads(link.frames[0]['raw'])['sample']['motors'][0]['error'],3)

    def test_stale_identity_and_nonce(self):
        link=Observer('bumi-01','A','192.0.2.1')
        link.record(packet('abc',4),'abc',.01)
        self.assertFalse(link.snapshot()['dds'])
        with self.assertRaises(ValueError):
            link.record(packet('abc'),'wrong',0)
        link.code='B'
        with self.assertRaises(ValueError):
            link.record(packet('abc'),'abc',0)
        self.assertEqual(len(link.frames),1)

    def test_expire_while_waiting_for_next_reply(self):
        link=Observer('a','A','192.0.2.1')
        link.record(packet('z'),'z',.01)
        link.received-=4
        self.assertFalse(link.snapshot()['dds'])
        self.assertIsNone(link.snapshot()['battery'])

    @unittest.skipUnless(sys.platform=='win32','Windows ICMP measurement')
    def test_windows_echo_loopback(self):
        link=Observer('a','A','127.0.0.1')
        link.probe.start()
        try:
            deadline=time.monotonic()+12
            while time.monotonic()<deadline and 'icmp_loss' not in link.snapshot():
                time.sleep(.05)
            self.assertEqual(link.snapshot()['icmp_loss'],0)
            self.assertFalse(link.snapshot()['dds'])
        finally:
            link.stop.set()
            link.probe.join(11)

    def test_independent_streams_and_bounded_trace(self):
        pool=LinkPool()
        a=pool.links['a']=Observer('a','A','192.0.2.1')
        b=pool.links['b']=Observer('b','B','192.0.2.2')
        for i in range(65):
            a.record(packet(i),i,.01)
        self.assertEqual(len(a.frames),60)
        self.assertEqual(len(b.frames),0)
        pool.snapshot(dict(id='a',ip='192.0.2.9',code='A'))
        self.assertTrue(a.stop.is_set())
        self.assertFalse(b.stop.is_set())
        pool.close()

    def test_process_timeout_reconnect_and_recovery(self):
        real=subprocess.Popen
        calls=[]
        def spawn(args,**kwargs):
            self.assertIn('-oStrictHostKeyChecking=yes',args)
            calls.append(args)
            script='import time; time.sleep(15)' if len(calls)==1 else (
                'import sys,json,time; request=json.loads(sys.stdin.readline()); '
                'msg='+repr(json.loads(packet('dummy')))+'; msg["nonce"]=request["nonce"]; '
                'print(json.dumps(msg),flush=True); time.sleep(15)')
            return real([sys.executable,'-c',script],**kwargs)
        link=Observer('a','A','192.0.2.1')
        with patch('links.subprocess.Popen',side_effect=spawn):
            link.worker.start()
            try:
                deadline=time.monotonic()+12
                while time.monotonic()<deadline and not link.snapshot()['dds']:
                    time.sleep(.05)
                self.assertTrue(link.snapshot()['dds'])
                self.assertEqual(link.snapshot()['loss'],50)
                self.assertEqual(len(calls),2)
            finally:
                link.stop.set()
                link.worker.join(7)
            self.assertFalse(link.worker.is_alive())
