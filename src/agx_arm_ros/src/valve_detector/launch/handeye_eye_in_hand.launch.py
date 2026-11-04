"""Static eye-in-hand TF; configuration defaults preserve the calibrated digits."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from valve_detector.handeye_config import handeye_defaults


def generate_launch_description():
    defaults = handeye_defaults()
    declarations = [DeclareLaunchArgument(key, default_value=value) for key, value in defaults.items()]
    arguments = []
    for key in defaults:
        arguments.extend(['--' + key.replace('_', '-'), LaunchConfiguration(key)])
    return LaunchDescription(declarations + [
        Node(package='tf2_ros', executable='static_transform_publisher',
             name='handeye_gripper_to_camera_link', output='screen', arguments=arguments),
    ])
