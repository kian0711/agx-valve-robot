"""URDF display model and forward geometry, isolated from arm control."""
import logging
import math
import xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
from ament_index_python.packages import get_package_share_directory
from agx_arm_bridge.urdf_mesh import dae_buffer

_exception_logger = logging.getLogger('valve_detector.arm_model')


class ArmModel:
    def __init__(self, effector_type):
        self.effector_type = effector_type
        self.model = []
        self.visuals = []
        self.mesh_buffers = {}
        self.link_transforms = {}
        self.model_source = ''
        self.model_error = ''
        try:
            root = Path(get_package_share_directory('agx_arm_description'))
            import xacro
            source = root / ('agx_arm_urdf/nero/urdf/nero_description.urdf'
                             if self.effector_type == 'none' else
                             'agx_arm_urdf/nero/urdf/nero_with_gripper_description.xacro')
            self.model_source = str(source.resolve())
            tree = ET.fromstring(xacro.process_file(str(source)).toxml())
            for link in tree.findall('link'):
                for visual in link.findall('visual'):
                    mesh = visual.find('geometry/mesh')
                    if mesh is None:
                        continue
                    uri = mesh.attrib['filename']
                    package, relative = uri.removeprefix('package://').split('/', 1)
                    mesh_path = Path(get_package_share_directory(package)) / relative
                    ident = str(len(self.visuals))
                    self.mesh_buffers[ident] = dae_buffer(mesh_path)
                    origin = visual.find('origin')
                    self.visuals.append({'id': ident, 'link': link.attrib['name'], 'uri': uri,
                        'xyz': [float(v) for v in origin.attrib.get('xyz', '0 0 0').split()] if origin is not None else [0, 0, 0],
                        'rpy': [float(v) for v in origin.attrib.get('rpy', '0 0 0').split()] if origin is not None else [0, 0, 0],
                        'scale': [float(v) for v in mesh.attrib.get('scale', '1 1 1').split()],
                        'vertices': len(self.mesh_buffers[ident])//36})
                    spec = self.visuals[-1]
                    local = np.eye(4)
                    r, p, y = spec['rpy']
                    local[:3, :3] = self._rotation([0, 0, 1], y) @ self._rotation([0, 1, 0], p) @ self._rotation([1, 0, 0], r) @ np.diag(spec['scale'])
                    local[:3, 3] = spec['xyz']
                    spec['matrix'] = local.tolist()
            for joint in tree.findall('joint'):
                origin = joint.find('origin')
                axis = joint.find('axis')
                mimic = joint.find('mimic')
                self.model.append({
                    'name': joint.attrib['name'], 'type': joint.attrib['type'],
                    'parent': joint.find('parent').attrib['link'],
                    'child': joint.find('child').attrib['link'],
                    'xyz': [float(v) for v in origin.attrib.get('xyz', '0 0 0').split()] if origin is not None else [0, 0, 0],
                    'rpy': [float(v) for v in origin.attrib.get('rpy', '0 0 0').split()] if origin is not None else [0, 0, 0],
                    'axis': [float(v) for v in axis.attrib['xyz'].split()] if axis is not None else [1, 0, 0],
                    'mimic': dict(mimic.attrib) if mimic is not None else None,
                })
        except Exception as exc:
            _exception_logger.warning('web_arm.WebArm.__init__: exception handled (details omitted)')
            self.model_error = str(exc)

    @staticmethod
    def _rotation(axis, angle):
        axis = np.asarray(axis, dtype=float)
        axis /= np.linalg.norm(axis)
        x, y, z = axis
        skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
        return np.eye(3) + math.sin(angle)*skew + (1-math.cos(angle))*(skew@skew)


    def geometry(self, angles):
        if not self.model:
            return []
        angles = dict(angles)
        for joint in self.model:
            mimic = joint.get('mimic')
            if mimic and mimic['joint'] in angles:
                angles[joint['name']] = angles[mimic['joint']]*float(mimic.get('multiplier', 1))+float(mimic.get('offset', 0))
        children = {j['child'] for j in self.model}
        parents = {j['parent'] for j in self.model}
        matrices = {p: np.eye(4) for p in parents-children}
        remaining = list(self.model)
        segments = []
        for _ in range(len(self.model)):
            for joint in remaining[:]:
                if joint['parent'] not in matrices:
                    continue
                if joint['type'] != 'fixed' and joint['name'] not in angles:
                    remaining.remove(joint)
                    continue
                transform = np.eye(4)
                roll, pitch, yaw = joint['rpy']
                rotation = self._rotation([0, 0, 1], yaw) @ self._rotation([0, 1, 0], pitch) @ self._rotation([1, 0, 0], roll)
                transform[:3, :3] = rotation
                transform[:3, 3] = joint['xyz']
                motion = np.eye(4)
                if joint['type'] in ('revolute', 'continuous'):
                    motion[:3, :3] = self._rotation(joint['axis'], angles[joint['name']])
                elif joint['type'] == 'prismatic':
                    motion[:3, 3] = np.asarray(joint['axis'])*angles[joint['name']]
                parent = matrices[joint['parent']]
                child = parent @ transform @ motion
                matrices[joint['child']] = child
                segments.append({'a': parent[:3, 3].tolist(), 'b': child[:3, 3].tolist(), 'name': joint['name']})
                remaining.remove(joint)
        self.link_transforms = {name: matrix.tolist() for name, matrix in matrices.items()}
        return segments
