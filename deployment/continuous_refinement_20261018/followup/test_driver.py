import importlib.util,xml.etree.ElementTree as ET,urllib.request,json
from pyAgxArm import create_agx_arm_config
spec=importlib.util.spec_from_file_location('guard_candidate','/tmp/jog_followup/servo_guard.py');g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
h=create_agx_arm_config(robot='nero',comm='can',channel='can0',firmeware_version='v120')['joint_limits']
p='/home/dog/agx_arm_ws/install/agx_arm_description/share/agx_arm_description/agx_arm_urdf/nero/urdf/nero_description.urdf'
m={j.attrib['name']:(float(j.find('limit').attrib['lower']),float(j.find('limit').attrib['upper'])) for j in ET.parse(p).findall('joint') if j.attrib['type']=='revolute'}
limits=g.intersect_position_limits(h,m)
assert all(limits[n][0]>=h[n][0] and limits[n][0]>=m[n][0] and limits[n][1]<=h[n][1] and limits[n][1]<=m[n][1] for n in limits)
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=4));r=a['driver_report'];names=list(h);actual=dict(zip(names,r['start_q']));target=r['last_command_q']
g.validate_servo_setpoint(names,target,[0.]*7,actual,h)
try:g.validate_servo_setpoint(names,target,[0.]*7,actual,limits)
except ValueError:print('PASS: recorded target accepted by old SDK-only guard is rejected by model/hardware intersection')
else:raise AssertionError('Recorded faulty command must be rejected')
assert abs(limits['joint4'][1]-2.138)<1e-12
print('PASS: all seven command bounds stay inside both hardware and model, with existing .002 rad Servo margin')
