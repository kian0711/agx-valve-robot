from pathlib import Path
p=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector/arm_bridge.py')
s=p.read_text()
old="            elif self.hold_joint_name is None and not getattr(self, 'continuous_active', False):\n"
new="""            elif (self.hold_joint_name is None
                  and not getattr(self, 'continuous_active', False)
                  and not getattr(self, 'continuous_starting', False)):
"""
assert s.count(old)==1
s=s.replace(old,new)
old="""                deviation = cartesian_jog_deviation(self.hold_origin_p, self.hold_origin_q,
                                                    current_p, current_q,
                                                    self.hold_axis, self.hold_direction)
"""
new="""                if self.hold_origin_p is None or self.hold_origin_q is None:
                    deviation = '点动起始位姿缺失'
                else:
                    deviation = cartesian_jog_deviation(self.hold_origin_p, self.hold_origin_q,
                                                        current_p, current_q,
                                                        self.hold_axis, self.hold_direction)
"""
assert s.count(old)==1
s=s.replace(old,new)
compile(s,str(p),'exec')
Path('/tmp/arm_bridge_jog_fixed.py').write_text(s)
print('Candidate written')
