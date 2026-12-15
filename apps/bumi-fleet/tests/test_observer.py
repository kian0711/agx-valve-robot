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

    def test_frozen_sequence_expires_even_if_sender_claims_freshness(self):
        link=Observer('a','A','192.0.2.1')
        link.record(packet('first'),'first',.01)
        link.sample_since-=4
        link.record(packet('second'),'second',.01)
        self.assertFalse(link.snapshot()['dds'])
        self.assertIsNone(link.snapshot()['mode'])
        self.assertFalse(link.snapshot()['faults'])
        recovered=json.loads(packet('third'))
        recovered['seq']=4
        link.record(json.dumps(recovered),'third',.01)
        self.assertTrue(link.snapshot()['dds'])
        with self.assertRaises(ValueError):
            link.record(packet('old'),'old',.01)

    def test_fault_changes_are_searchable_without_duplicate_or_false_recovery(self):
        from server import Fleet
        with tempfile.TemporaryDirectory() as folder:
            fleet=Fleet(Path(folder)/'events.sqlite3')
            fleet.shutdown.set()
            fleet.worker.join()
            try:
                r=fleet.robots['bumi-01']
                r.update(code='A',ip='192.0.2.1')
                link=Observer(r['id'],'A',r['ip'])
                fleet.links.links[r['id']]=link
                msg=json.loads(packet('alarm'))
                msg['sample']['bms']['battery_alarm']=8
                msg['sample']['motors']=[dict(id=6,error=4,temperature=45),dict(id=7,error=0,temperature=50)]
                link.record(json.dumps(msg),'alarm',.01)
                fleet._advance()
                fleet._advance()
                self.assertEqual(link.snapshot()['peak_temperature'],50)
                self.assertEqual(link.snapshot()['faults'],['BMS=8','M6=4'])
                self.assertEqual(r['mode'],'待机')
                link.received-=4
                fleet._advance()
                fleet.events.mailbox.join()
                self.assertEqual(fleet.logs_page({'q':['M6=4']})['total'],1)
                self.assertEqual(fleet.logs_page({'q':['告警已清除']})['total'],0)
                clean=json.loads(packet('reset'))
                clean['seq']=4
                link.record(json.dumps(clean),'reset',.01)
                fleet._advance()
                fleet.events.mailbox.join()
                self.assertEqual(fleet.logs_page({'q':['告警已清除']})['total'],1)
            finally:
                fleet.close()

    def test_five_workers_isolate_one_bad_identity_and_reconnect(self):
        real=subprocess.Popen
        pool=LinkPool()
        calls=[]
        def spawn(args,**kwargs):
            i=int(args[-2].split('.')[-1])
            calls.append(i)
            code='incorrect' if i==3 and calls.count(i)==1 else 'R'+str(i)
            script="""import json, sys
from types import SimpleNamespace as NS
import bumi_observer
status=NS(workmode=INDEX,imu_data=NS(ori=[0,0,0,1],angular_vel=[0]*3,linear_acc=[0]*3),
          motor_data=[],bms_data=NS(battery_soc=70+INDEX,battery_alarm=0,battery_temp=23,battery_soh=95))
ctrl=NS(init=lambda:True,subscribe_robot_hardware_status=lambda callback:callback(status))
sdk=NS(HighController=NS(instance=lambda:ctrl),ControlCmd=NS(__members__=['CHEER']))
bumi_observer.serve(sdk,IDENTITY,sys.stdin,sys.stdout)
""".replace('INDEX',str(i)).replace('IDENTITY',repr(code))
            return real([sys.executable,'-u','-c',script],cwd=Path(__file__).resolve().parents[1],**kwargs)
        with patch('links.subprocess.Popen',side_effect=spawn), patch.object(Observer,'measure',return_value=None):
            try:
                for i in range(1,6):
                    pool.connect(dict(id=str(i),code='R'+str(i),ip='192.0.2.'+str(i)))
                workers=list(pool.links.values())
                deadline=time.monotonic()+10
                while time.monotonic()<deadline and not all(w.snapshot()['dds'] for w in workers):
                    time.sleep(.025)
                self.assertEqual([w.snapshot().get('battery') for w in workers],[71,72,73,74,75])
                self.assertEqual([calls.count(i) for i in range(1,6)],[1,1,2,1,1])
                for i,w in enumerate(workers,1):
                    with w.lock:
                        self.assertTrue(all(json.loads(row['raw'])['code']=='R'+str(i) for row in w.frames))
                pool.disconnect('3')
                self.assertEqual(len(pool.links),4)
                self.assertTrue(all(not w.stop.is_set() for w in pool.links.values()))
            finally:
                pool.close()
                for w in workers:
                    w.worker.join(7)
                    self.assertFalse(w.worker.is_alive())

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

    def test_protection_mode_and_motor_error_decoding(self):
        link=Observer('a','A','192.0.2.1')
        msg=json.loads(packet('z'))
        msg['sample'].update(workmode=26,motors=[dict(id=1,error=11,temperature=60),dict(id=2,error=247,temperature=33)])
        link.record(json.dumps(msg),'z',.01)
        view=link.snapshot()
        self.assertIn('保护模式 26',view['faults'])
        self.assertIn('M1 · 0x0B · MOS 过温',view['error_details'])
        self.assertIn('M2 · 0xF7 · 未知错误',view['error_details'])
        self.assertIsNone(view['battery_temp'])
        link.received-=10
        self.assertIsNone(link.snapshot()['mode_label'])
        self.assertFalse(link.snapshot()['error_details'])

    def test_independent_ssh_parameters(self):
        r=Observer('a','A','192.0.2.1',dict(port=2222,username='noetix'))
        args=r.ssh_command()
        self.assertEqual(args[args.index('-p')+1],'2222')
        self.assertEqual(args[args.index('-l')+1],'noetix')
        self.assertNotIn('-p',Observer('b','B','192.0.2.2').ssh_command())
        from operations import Operations, DEFAULTS
        for changes in [dict(port=65536),dict(username='-oProxyCommand=bad')]:
            with self.assertRaises(ValueError):
                Operations.validate({**DEFAULTS,**changes})
