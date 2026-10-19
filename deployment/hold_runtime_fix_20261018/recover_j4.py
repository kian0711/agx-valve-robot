"""Supervised, bounded J4 inward alignment using measured CAN feedback."""
import json,math,time,subprocess,sys
from pathlib import Path
from pyAgxArm import create_agx_arm_config,AgxArmFactory
import urllib.request
BASE='http://127.0.0.1:8082';NAMES=['joint'+str(i) for i in range(1,8)]
def web(path):return json.load(urllib.request.urlopen(BASE+path,timeout=4))
a=web('/api/arm/status');c=web('/api/chassis/state');t=a['telemetry'];s=c.get('state') or {}
assert t.get('fresh') and not any(t.get(k) for k in ('busy','holding','controller_active')) and not t.get('error'),'Arm not stationary/healthy'
assert c.get('connected') and (s.get('estop') or {}).get('available') and not s['estop'].get('active') and not(s.get('nav_serial') or {}).get('active'),'Chassis guard failed'
limits={n:tuple(math.radians(v) for v in a['joint_limits_deg'][n]) for n in NAMES};baseline=[t['joints'][n] for n in NAMES]
config=create_agx_arm_config(robot='nero',comm='can',channel='can0',firmeware_version='v120')
assert all(config['joint_limits'][n][0]<=q<=config['joint_limits'][n][1] for n,q in zip(NAMES,baseline)),'Start outside hardware bounds'
lo,hi=limits['joint4'];target=list(baseline);target[3]=hi-math.radians(.5)
assert baseline[3]>hi and 0<baseline[3]-target[3]<math.radians(1.),'J4 retreat outside approved one-degree envelope'
assert all(lo<=q<=hi for n,q in zip(NAMES,target) for lo,hi in [limits[n]]),'Target outside model bounds'
print(json.dumps({'planned':'J4 inward only','start_deg':math.degrees(baseline[3]),'target_deg':math.degrees(target[3]),'speed_percent':1,'no_auto_enable':True},ensure_ascii=False),flush=True)
units=['agx-web.service','agx-arm-servo.service','agx-arm-planning.service','agx-arm-driver.service']
arm=None;moving=False;success=False;rows=[]
try:
 subprocess.run(['systemctl','--user','stop',*units],check=True,timeout=30,capture_output=True)
 arm=AgxArmFactory.create_arm(config);arm.connect()
 deadline=time.monotonic()+5
 while time.monotonic()<deadline:
  q=arm.get_joint_angles();st=arm.get_arm_status()
  if q is not None and q.hz>=10 and st is not None and st.hz>=10:break
  time.sleep(.05)
 else:raise RuntimeError('Fresh CAN feedback unavailable')
 assert st.msg.arm_status==0 and st.msg.ctrl_mode==1,'Normal CAN control required'
 assert arm.get_joint_enable_status(255),'Arm is not fully enabled; this recovery will not enable it'
 start=list(q.msg)
 assert max(abs(x-y) for x,y in zip(start,baseline))<math.radians(.1),'Robot changed before recovery'
 target=list(start);target[3]=limits['joint4'][1]-math.radians(.5)
 # Confirm measured stationary position without sending commands.
 anchor=start;stable=time.monotonic()
 while time.monotonic()-stable<.4:
  q=arm.get_joint_angles();assert q is not None and q.hz>=10
  assert max(abs(x-y) for x,y in zip(q.msg,anchor))<math.radians(.03),'Robot is moving; cancel recovery'
  time.sleep(.02)
 arm.set_speed_percent(1)
 moving=True
 arm.move_j(target)
 deadline=time.monotonic()+8;stable=None
 while time.monotonic()<deadline:
  q=arm.get_joint_angles();st=arm.get_arm_status()
  if q is None or q.hz<10 or st is None or st.hz<10 or st.msg.arm_status!=0:raise RuntimeError('Feedback/fault during inward recovery')
  current=list(q.msg);rows.append(current)
  if any(abs(current[i]-start[i])>math.radians(.15) for i in range(7) if i!=3):raise RuntimeError('Unrequested joint moved')
  if current[3]>start[3]+math.radians(.05) or current[3]<target[3]-math.radians(.15):raise RuntimeError('J4 moved outside inward corridor')
  if abs(current[3]-target[3])<math.radians(.08):
   if stable is None:stable=time.monotonic()
   elif time.monotonic()-stable>=.5:
    success=True;moving=False
    print(json.dumps({'reached':True,'actual_deg':[round(math.degrees(v),4) for v in current]},ensure_ascii=False),flush=True);break
  else:stable=None
  time.sleep(.02)
 else:raise RuntimeError('Inward recovery timed out')
except BaseException:
 if arm is not None and moving:
  arm.electronic_emergency_stop()
 raise
finally:
 if arm is not None:arm.disconnect()
 Path('/home/dog/agx_arm_ws/records/bounded_j4_alignment.json').write_text(json.dumps({'success':success,'samples_rad':rows,'baseline_rad':baseline,'target_rad':target},indent=2))
 subprocess.run(['systemctl','--user','start','agx-arm-driver.service','agx-arm-planning.service','agx-arm-servo.service','agx-web.service'],check=True,timeout=30,capture_output=True)
 print('Restored services; no enable command sent',flush=True)
