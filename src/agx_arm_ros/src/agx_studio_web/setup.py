from glob import glob
import os
from setuptools import setup
package_name = 'agx_studio_web'
# Local recovery files live beside the UI and must not enter the install tree.
static_assets = sorted(path for path in glob('static/*')
                       if os.path.isfile(path) and '.before-' not in os.path.basename(path))
setup(name=package_name, version='0.1.0', packages=[package_name],
      data_files=[('share/ament_index/resource_index/packages', ['resource/' + package_name]),
                  ('share/' + package_name, ['package.xml', 'CHANGELOG.rst']),
                  ('share/' + package_name + '/static', static_assets),
                  ('share/' + package_name + '/config', glob('config/*'))],
      install_requires=['setuptools'], zip_safe=True,
      maintainer='kian', maintainer_email='pengyu9711@163.com',
      description='AGX Studio agx_studio_web extracted implementation.', license='BSD-3-Clause')
