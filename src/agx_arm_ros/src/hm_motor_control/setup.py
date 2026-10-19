from setuptools import setup
setup(name='hm_motor_control',version='0.1.0',packages=['hm_motor_control'],
      data_files=[('share/ament_index/resource_index/packages',['resource/hm_motor_control']),
                  ('share/hm_motor_control',['package.xml'])],
      install_requires=['setuptools'],zip_safe=True,
      entry_points={'console_scripts':['hm_motor_node=hm_motor_control.node:main']})
