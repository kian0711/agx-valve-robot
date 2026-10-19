"""Read the workspace's COLLADA visual meshes into WebGL vertex buffers."""
import xml.etree.ElementTree as ET
import numpy as np


def dae_buffer(path):
    root = ET.parse(path).getroot()
    ns = {'c': 'http://www.collada.org/2005/11/COLLADASchema'}
    effects = {}
    for effect in root.findall('c:library_effects/c:effect', ns):
        color = effect.find('.//c:diffuse/c:color', ns)
        effects[effect.attrib['id']] = np.fromstring(color.text, sep=' ')[:3] if color is not None else np.array([.5, .5, .5])
    materials = {}
    for material in root.findall('c:library_materials/c:material', ns):
        effect = material.find('c:instance_effect', ns)
        materials[material.attrib['id']] = effects.get(effect.attrib['url'].lstrip('#'), np.array([.5, .5, .5]))
    geometries = {}
    for geometry in root.findall('c:library_geometries/c:geometry', ns):
        mesh = geometry.find('c:mesh', ns)
        sources = {}
        for source in mesh.findall('c:source', ns):
            accessor = source.find('c:technique_common/c:accessor', ns)
            sources[source.attrib['id']] = np.fromstring(source.find('c:float_array', ns).text, sep=' ').reshape(-1, int(accessor.attrib.get('stride', '3')))
        vertices = {v.attrib['id']: v.find('c:input', ns).attrib['source'].lstrip('#') for v in mesh.findall('c:vertices', ns)}
        groups = []
        for triangles in mesh.findall('c:triangles', ns):
            inputs = triangles.findall('c:input', ns)
            stride = max(int(i.attrib.get('offset', '0')) for i in inputs)+1
            indices = np.fromstring(triangles.find('c:p', ns).text, sep=' ', dtype=int).reshape(-1, stride)
            vertex = next(i for i in inputs if i.attrib['semantic'] == 'VERTEX')
            xyz = sources[vertices[vertex.attrib['source'].lstrip('#')]][indices[:, int(vertex.attrib.get('offset', '0'))], :3]
            color = materials.get(triangles.attrib.get('material', ''), np.array([.45, .55, .65]))
            groups.append((xyz, color))
        geometries[geometry.attrib['id']] = groups
    chunks = []
    unit = root.find('c:asset/c:unit', ns)
    scale = float(unit.attrib.get('meter', '1')) if unit is not None else 1.
    def visit(node, parent):
        transform = parent.copy()
        for element in node:
            tag = element.tag.split('}')[-1]
            if tag == 'matrix':
                transform = transform @ np.fromstring(element.text, sep=' ').reshape(4, 4)
            elif tag in ('translate', 'scale', 'rotate'):
                raise ValueError('Unsupported COLLADA scene transform: '+tag)
        for instance in node.findall('c:instance_geometry', ns):
            for xyz, color in geometries[instance.attrib['url'].lstrip('#')]:
                xyz = (xyz @ transform[:3, :3].T + transform[:3, 3])*scale
                face = xyz.reshape(-1, 3, 3)
                normals = np.cross(face[:, 1]-face[:, 0], face[:, 2]-face[:, 0])
                normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
                chunks.append(np.column_stack([xyz, np.repeat(normals, 3, axis=0), np.tile(color, (len(xyz), 1))]))
        for child in node.findall('c:node', ns):
            visit(child, transform)
    for node in root.findall('c:library_visual_scenes/c:visual_scene/c:node', ns):
        visit(node, np.eye(4))
    if not chunks:
        raise ValueError('COLLADA contains no supported triangle geometry: '+str(path))
    return np.concatenate(chunks).astype('<f4').tobytes()
