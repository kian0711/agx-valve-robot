import json,math,numpy as np,xml.etree.ElementTree as E
from pathlib import Path
s=json.load(open('/tmp/axis_status.json'));d=s['driver_report'];root=E.parse('/home/dog/agx_arm_ws/install/agx_arm_description/share/agx_arm_description/agx_arm_urdf/nero/urdf/nero_description.urdf')
def rot(axis,a):
 x,y,z=axis;c=math.cos(a);t=1-c;ss=math.sin(a);return np.array([[t*x*x+c,t*x*y-ss*z,t*x*z+ss*y],[t*x*y+ss*z,t*y*y+c,t*y*z-ss*x],[t*x*z-ss*y,t*y*z+ss*x,t*z*z+c]])
def fk(q):
 poses={'base_link':np.eye(4),'world':np.eye(4)};joints=list(root.findall('joint'));angles=dict(zip(['joint'+str(i) for i in range(1,8)],q))
 for _ in range(20):
  for j in joints:
   parent=j.find('parent').get('link');child=j.find('child').get('link')
   if parent not in poses:continue
   o=j.find('origin');xyz=[float(v) for v in o.get('xyz','0 0 0').split()] if o is not None else [0]*3;rpy=[float(v) for v in o.get('rpy','0 0 0').split()] if o is not None else [0]*3
   t=np.eye(4);t[:3,3]=xyz;t[:3,:3]=rot([0,0,1],rpy[2])@rot([0,1,0],rpy[1])@rot([1,0,0],rpy[0]);m=np.eye(4)
   if j.get('type')=='revolute':m[:3,:3]=rot([float(v) for v in j.find('axis').get('xyz').split()],angles[j.get('name')])
   poses[child]=poses[parent]@t@m
 return poses['link7'][:3,3]
a=fk(d['start_q'])
for k in ['last_command_q','last_feedback_q','final_q']:print(k,'delta XYZ mm',((fk(d[k])-a)*1000).round(4).tolist())
print('Current model versus reported TCP mm',((fk(list(s['telemetry']['joints'].values())[:7])-np.array(s['telemetry']['p']))*1000).round(4).tolist())
