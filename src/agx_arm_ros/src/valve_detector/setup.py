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
        ('share/' + package_name, ['package.xml', 'CHANGELOG.rst']),
        (os.path.join('share', package_name, 'static'), glob('static/*')),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.py')),
        (os.path.join('share', package_name, 'config'), glob('config/*.yaml')),
        (os.path.join('share', package_name, 'config'),
         ['../valve_perception/config/valve_detector.yaml', '../valve_perception/config/handeye_eye_in_hand.yaml']),
    ],
    install_requires=['setuptools'],
    tests_require=['pytest', 'pytest-cov'],
    maintainer='kian',
    maintainer_email='pengyu9711@163.com',
    zip_safe=True,
    description='Detect valve-like targets from a camera image topic.',
    license='BSD-3-Clause',
    entry_points={
        'console_scripts': [
            'valve_detector = valve_detector.valve_detector_node:main',
            'valve_web = valve_detector.web_camera_valve:main',
            'agx-mode = valve_detector.mode:main',
            'agx-oneshot = valve_detector.oneshot_worker:main',
            'planning_boot = valve_detector.planning_boot:main',
        ],
    },
)
