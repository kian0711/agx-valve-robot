from glob import glob
import os
import platform
from setuptools import Extension, setup


def optional_extensions():
    # Other systems keep the pure Python detector.
    if platform.machine() != 'aarch64':
        return []
    return [Extension('valve_perception._hough_levels',
                      sources=['valve_perception/_hough_levels.cpp'],
                      include_dirs=['/usr/include/opencv4'],
                      libraries=['opencv_imgproc', 'opencv_core'],
                      extra_compile_args=['-std=c++14', '-O2', '-g0', '-fvisibility=hidden'],
                      language='c++', optional=True),
            Extension('valve_perception._wheel_bound',
                      sources=['valve_perception/_wheel_bound.cpp'],
                      extra_compile_args=['-std=c++14', '-O2', '-g0', '-fvisibility=hidden'],
                      language='c++', optional=True)]

package_name = 'valve_perception'
setup(name=package_name, version='0.1.0', packages=[package_name],
      ext_modules=optional_extensions(),
      data_files=[('share/ament_index/resource_index/packages', ['resource/' + package_name]),
                  ('share/' + package_name, ['package.xml', 'CHANGELOG.rst']),
                  ('share/' + package_name + '/static', glob('static/*')),
                  ('share/' + package_name + '/config', glob('config/*'))],
      install_requires=['setuptools'], zip_safe=True,
      maintainer='kian', maintainer_email='pengyu9711@163.com',
      description='AGX Studio valve_perception extracted implementation.', license='BSD-3-Clause')
