from setuptools import setup
from glob import glob
import os

package_name = 'agx_vision_grasp'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.py')),
        (os.path.join('share', package_name, 'config'), glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    description='Camera-to-MoveIt point-cloud grasp pipeline for AGX arms.',
    license='BSD-3-Clause',
    entry_points={
        'console_scripts': [
            'vision_grasp_pipeline = agx_vision_grasp.vision_grasp_pipeline:main',
        ],
    },
)
