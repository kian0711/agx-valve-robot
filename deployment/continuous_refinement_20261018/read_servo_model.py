import rclpy,xml.etree.ElementTree as ET,json
from pathlib import Path
from rcl_interfaces.srv import GetParameters
rclpy.init();n=rclpy.create_node('codex_read_existing_servo_model')
try:
 c=n.create_client(GetParameters,'/agx_servo/get_parameters');assert c.wait_for_service(timeout_sec=8)
 f=c.call_async(GetParameters.Request(names=['robot_description','moveit_servo.ee_frame_name','moveit_servo.planning_frame','moveit_servo.joint_topic']))
 rclpy.spin_until_future_complete(n,f,timeout_sec=10);assert f.done() and f.result()
 values=f.result().values;xml=values[0].string_value;Path('/tmp/current_servo_model.xml').write_text(xml)
 root=ET.fromstring(xml);sdk=ET.parse('/home/dog/agx_arm_ws/install/agx_arm_description/share/agx_arm_description/agx_arm_urdf/nero/urdf/nero_description.urdf')
 for joint in root.findall('joint'):
  if joint.get('type')=='revolute' or joint.find('child').get('link')=='tcp_link':
   origin=joint.find('origin');axis=joint.find('axis');lim=joint.find('limit');ref=next((j for j in sdk.findall('joint') if j.get('name')==joint.get('name')),None)
   def props(j):return {e.tag:e.attrib for e in j if e.tag in ('origin','axis','parent','child','limit')}
   print(json.dumps({'joint':joint.get('name'),'servo':props(joint),'different_from_feedback_model':props(joint)!=props(ref) if ref is not None else 'not-in-raw-model'},ensure_ascii=False))
 print('Servo parameters:',[v.string_value for v in values[1:]])
finally:n.destroy_node();rclpy.shutdown()
