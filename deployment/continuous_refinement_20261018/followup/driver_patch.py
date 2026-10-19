from pathlib import Path
import hashlib,json
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/agx_arm_ctrl/agx_arm_ctrl');out=Path('/tmp/jog_followup');manifest=json.loads((out/'manifest.json').read_text())
p=root/'servo_guard.py';s=p.read_text();manifest['driver/servo_guard.py']=hashlib.sha256(p.read_bytes()).hexdigest()
s+='''\n\ndef intersect_position_limits(hardware, model, margin=.002):
    """Honor the tighter hardware/model limit with the Servo stopping margin."""
    if set(hardware)!=set(model) or not math.isfinite(margin) or margin<0:
        raise ValueError('硬件和模型关节限位不匹配')
    result={}
    for name,(a,b) in hardware.items():
        lo,hi=model[name]
        if not all(math.isfinite(v) for v in (a,b,lo,hi)):raise ValueError('关节限位无效')
        lower=max(a,lo)+margin;upper=min(b,hi)-margin
        if lower>=upper:raise ValueError('关节限位交集为空')
        result[name]=(lower,upper)
    return result
'''
compile(s,str(p),'exec');(out/'servo_guard.py').write_text(s)
p=root/'agx_arm_ctrl_single_node.py';s=p.read_text();manifest['driver/agx_arm_ctrl_single_node.py']=hashlib.sha256(p.read_bytes()).hexdigest()
s=s.replace('from agx_arm_ctrl.servo_guard import validate_servo_stream_setpoint','from agx_arm_ctrl.servo_guard import validate_servo_stream_setpoint, intersect_position_limits',1)
a="        self.arm_limits = dict(config['joint_limits'])"
b="""        self.arm_limits = dict(config['joint_limits'])
        if self.is_nero:
            import xml.etree.ElementTree as ET
            model_path=Path(get_package_share_directory('agx_arm_description'))/'agx_arm_urdf/nero/urdf/nero_description.urdf'
            position_limits={j.attrib['name']:(float(j.find('limit').attrib['lower']),float(j.find('limit').attrib['upper']))
                             for j in ET.parse(model_path).findall('joint') if j.attrib['type']=='revolute'}
            self.arm_limits=intersect_position_limits(self.arm_limits,position_limits)
"""
assert a in s;s=s.replace(a,b,1);compile(s,str(p),'exec');(out/p.name).write_text(s);(out/'manifest.json').write_text(json.dumps(manifest));print('Driver command guard now uses tighter model/hardware limits; no model limits widened')
