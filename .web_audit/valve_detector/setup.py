from glob import glob
import os

from setuptools import setup


package_name = 'valve_detector'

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
    description='Detect valve-like targets from a camera image topic.',
    license='BSD-3-Clause',
    entry_points={
        'console_scripts': [
            'valve_detector = valve_detector.valve_detector_node:main',
            'valve_web = valve_detector.web_camera_valve:main',
            'planning_boot = valve_detector.planning_boot:main',
        ],
    },
)
