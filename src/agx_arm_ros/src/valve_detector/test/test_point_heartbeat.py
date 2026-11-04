import unittest,time,types
from valve_detector.point_valve_task import PointValveTask
class Arm:
 def __init__(self):self.commands=[];self.fresh=True;self.seq=None
 def workflow_sample(self):return {'fresh':self.fresh,'p':[.01,0,0] if self.seq else [0,0,0]}
 def submit(self,d):
  self.commands.append((time.monotonic(),dict(d)))
  if d['cmd']=='xyz_move':self.seq=d['seq']
 def snapshot(self):return {'xyz_operation':{'seq':self.seq,'phase':'done'}}
class TestHeartbeat(unittest.TestCase):
 def setup_task(self):
  arm=Arm();task=PointValveTask(types.SimpleNamespace(node=types.SimpleNamespace(arm=arm)))
  task.client='test';task.guard_valid_until=time.monotonic()+3
  return task,arm
 def test_slow_network_does_not_starve_xyz(self):
  t,a=self.setup_task();calls=[]
  def guard():
   if calls:time.sleep(1.8)
   calls.append(1);t.guard_valid_until=time.monotonic()+3
  t.guard=guard;t.move([10,0,0],5)
  stamps=[ts for ts,d in a.commands if d['cmd']=='xyz_heartbeat']
  self.assertGreaterEqual(len(stamps),7)
  self.assertLess(max(y-x for x,y in zip(stamps,stamps[1:])),.6)
  self.assertFalse(any(d['cmd']=='stop' for _,d in a.commands))
  count=len(a.commands);time.sleep(.25);self.assertEqual(len(a.commands),count)
 def test_stale_base_lease_stops(self):
  t,a=self.setup_task();t.guard_valid_until=time.monotonic()+.1
  with self.assertRaisesRegex(ValueError,'底盘状态'):
   with t.xyz_keepalive(1):time.sleep(.4)
  self.assertTrue(t.cancel.is_set());self.assertTrue(any(d['cmd']=='stop' for _,d in a.commands))
 def test_feedback_loss_stops(self):
  t,a=self.setup_task();a.fresh=False
  with self.assertRaisesRegex(ValueError,'反馈失效'):
   with t.xyz_keepalive(1):time.sleep(.1)
  self.assertTrue(any(d['cmd']=='stop' for _,d in a.commands))
 def test_guard_skips_blocking_battery(self):
  t,a=self.setup_task();seen=[]
  def chassis_state(**kw):
   seen.append(kw)
   return {'connected':True,'estop':{'available':True,'active':False},'pose':{'x':0,'y':0,'yaw':0,'time':time.time()}}
  t.bridge.chassis_state=chassis_state;t.guard()
  self.assertEqual(seen,[{'include_battery':False}])
  self.assertGreater(t.guard_valid_until,time.monotonic())
 def test_cancel_stops(self):
  t,a=self.setup_task()
  with self.assertRaisesRegex(ValueError,'取消'):
   with t.xyz_keepalive(1):t.cancel.set();time.sleep(.3)
  self.assertTrue(any(d['cmd']=='stop' for _,d in a.commands))
if __name__=='__main__':unittest.main()
