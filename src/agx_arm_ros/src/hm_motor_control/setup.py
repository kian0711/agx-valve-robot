from glob import glob
from setuptools import setup

package_name = 'hm_motor_control'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml', 'CHANGELOG.rst']),
        ('share/' + package_name + '/deploy', glob('deploy/*')),
        ('share/' + package_name + '/config', ['../../../../deploy/config/site.yaml']),
    ],
    install_requires=['setuptools'],
    tests_require=['pytest', 'pytest-cov'],
    maintainer='kian',
    maintainer_email='pengyu9711@163.com',
    license='BSD-3-Clause',
    description='HM motor debugging ROS node and localhost Web bridge.',
    zip_safe=True,
    entry_points={'console_scripts': ['hm_motor_node = hm_motor_control.node:main']},
)
