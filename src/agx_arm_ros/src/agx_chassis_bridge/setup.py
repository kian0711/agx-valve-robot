from glob import glob
import os
from setuptools import setup
package_name = 'agx_chassis_bridge'
setup(name=package_name, version='0.1.0', packages=[package_name],
      data_files=[('share/ament_index/resource_index/packages', ['resource/' + package_name]),
                  ('share/' + package_name, ['package.xml', 'CHANGELOG.rst']),
                  ('share/' + package_name + '/static', glob('static/*')),
                  ('share/' + package_name + '/config', glob('config/*'))],
      install_requires=['setuptools'], zip_safe=True,
      maintainer='kian', maintainer_email='pengyu9711@163.com',
      description='AGX Studio agx_chassis_bridge extracted implementation.', license='BSD-3-Clause')
