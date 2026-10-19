import rclpy,json,time,urllib.request,math
from sensor_msgs.msg import JointState
rclpy.init();node=rclpy.create_node('codex_readonly_feedback_comparison');rows=[]
node.create_subscription(JointState,'/feedback/joint_states',lambda m:rows.append({'at':time.time(),'q':dict(zip(m.name,m.position))}),1)
deadline=time.monotonic()+3
while time.monotonic()<deadline:rclpy.spin_once(node,timeout_sec=.05)
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=3));publishers=node.get_publishers_info_by_topic('/feedback/joint_states')
print(json.dumps({'ros_samples':len(rows),'publishers':[{'node':x.node_name,'namespace':x.node_namespace} for x in publishers],'ros_q':rows[-1]['q'] if rows else None,'web_q':a['telemetry']['joints'],'web_fresh':a['telemetry']['fresh'],'ready':a.get('jog_ready'),'reason':a.get('jog_reason')},ensure_ascii=False,indent=2))
node.destroy_node();rclpy.shutdown()
