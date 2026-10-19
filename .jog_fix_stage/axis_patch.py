from pathlib import Path
import hashlib,json
p=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/continuous_jog.py');s=p.read_text();digest=hashlib.sha256(p.read_bytes()).hexdigest()
a="        self.operation_generation += 1\n"
b="""        actual = dict(zip(self.joints.name, self.joints.position))
        if joint is None:
            for name, (lo, hi) in JOINT_LIMITS.items():
                if name not in actual or not math.isfinite(actual[name]) or not lo <= actual[name] <= hi:
                    raise ValueError('末端连续控制起点超出模型关节限位：'+name+'；请先恢复到有效姿态')
        pose = self.tcp.pose
        self.continuous_origin_p = [pose.position.x, pose.position.y, pose.position.z]
        self.continuous_origin_q = [pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w]
        self.operation_generation += 1
"""
assert s.count(a)==1;s=s.replace(a,b,1)
a="        self.lease_pub.publish(Bool(data=True))\n"
b="""        if self.hold_joint_name is None:
            from .arm_bridge import cartesian_jog_deviation
            pose = self.tcp.pose
            p = [pose.position.x, pose.position.y, pose.position.z]
            q = [pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w]
            self.continuous_report['frame'] = 'base_link'
            self.continuous_report['actual_tcp_delta_mm'] = [round((b-a)*1000., 4) for a,b in zip(self.continuous_origin_p,p)]
            deviation = cartesian_jog_deviation(self.continuous_origin_p, self.continuous_origin_q,
                                                p, q, self.hold_axis, self.hold_direction)
            if deviation:
                self._stop(deviation+'，连续控制已停止')
                return
        self.lease_pub.publish(Bool(data=True))
"""
assert s.count(a)==1;s=s.replace(a,b,1)
compile(s,str(p),'exec')
Path('/tmp/continuous_axis_guard.py').write_text(s)
Path('/tmp/continuous_axis_guard.sha').write_text(digest)
print('Candidate ready; safeguards preserve existing 2 mm / 2 degree thresholds')
