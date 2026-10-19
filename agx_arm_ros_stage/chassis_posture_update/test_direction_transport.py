import importlib.util
from pathlib import Path
import json
import sys
import time
import unittest
from types import SimpleNamespace as S
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('direction',Path(__file__).with_name('chassis_direction.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Tests(unittest.TestCase):
    def test_speed_bounds_and_defaults(self):
        self.assertEqual(m.velocity({'direction':'forward'})['linear']['x'],.2)
        self.assertEqual(m.velocity({'direction':'back','linear':.8})['linear']['x'],-.8)
        for v in [.19,.81,float('nan'),True]:
            with self.assertRaises(ValueError):m.velocity({'direction':'forward','linear':v})

    def run_relay(self,output):
        client=S(token=__import__('os').environ.get('AGX_PASSWORD', ''));node=S(chassis=S(client=client,HOST='test-host'))
        control=m.ChassisDirection(node);control._guard=lambda job:None
        sent=[]
        class Timeout(Exception):pass
        class Socket:
            def send(self,data):sent.append(json.loads(data))
            def close(self,**kw):pass
            def recv(self):
                control.job['seen']=time.monotonic()
                if not output:raise Timeout()
                control.job['cancel'].set()
                return json.dumps({'op':'publish','topic':'/cmd_vel_raw','msg':{'linear':{'x':.2,'y':0},'angular':{'z':0}}})
        urls=[]
        def connect(url,**kw):urls.append(url);return Socket()
        with patch.dict(sys.modules,{'websocket':S(create_connection=connect,WebSocketTimeoutException=Timeout)}):
            control.command({'action':'start','client':'test','seq':1,'direction':'forward','linear':.2})
            control.worker.join(timeout=3)
            self.assertFalse(control.worker.is_alive())
        self.assertTrue(urls[0].endswith('/api/rt'))
        moving=[x for x in sent if x.get('op')=='publish' and x['msg']['linear']['x']!=0]
        self.assertTrue(moving);self.assertEqual(moving[0]['topic'],'/cmd_vel')
        self.assertEqual(sent[-2:],[m.ZERO,m.ZERO])
        return control

    def test_release_sends_zero_and_records_output(self):
        control=self.run_relay(True)
        self.assertEqual(control.report['nonzero_output_frames'],1)
        self.assertTrue(control.report['zero_sent'])

    def test_absent_output_stops_and_sends_zero(self):
        control=self.run_relay(False)
        self.assertIn('底盘未输出移动速度',control.report['stop_reason'])
        self.assertTrue(control.report['zero_sent'])

if __name__=='__main__':unittest.main()
