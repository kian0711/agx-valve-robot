import time,json
from pyAgxArm import create_agx_arm_config,AgxArmFactory
config=create_agx_arm_config(robot='nero',comm='can',channel='can0',firmeware_version='v120')
arm=AgxArmFactory.create_arm(config)
try:
 arm.connect();deadline=time.monotonic()+3
 while time.monotonic()<deadline:
  q=arm.get_joint_angles();st=arm.get_arm_status()
  if q is not None and q.hz>=10 and st is not None and st.hz>=10 and all(arm.get_driver_states(i) is not None for i in range(1,8)):break
  time.sleep(.05)
 print(json.dumps({'readonly':True,'enabled':[bool(arm.get_joint_enable_status(i)) for i in range(1,8)],'joint_hz':q.hz if q else None,'joints_rad':list(q.msg) if q else None,'ctrl_mode':st.msg.ctrl_mode if st else None,'arm_status':st.msg.arm_status if st else None},ensure_ascii=False),flush=True)
finally:arm.disconnect()
