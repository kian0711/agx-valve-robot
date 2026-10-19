from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    params_file = DeclareLaunchArgument(
        'params_file',
        default_value=PathJoinSubstitution([
            FindPackageShare('valve_detector'), 'config', 'valve_detector.yaml'
        ]),
        description='Valve detector parameter file',
    )
    image_topic = DeclareLaunchArgument(
        'image_topic', default_value='/camera/color/image_raw',
        description='Input sensor_msgs/Image topic',
    )
    return LaunchDescription([
        params_file,
        image_topic,
        Node(
            package='valve_detector',
            executable='valve_detector',
            name='valve_detector',
            output='screen',
            parameters=[LaunchConfiguration('params_file'), {
                'image_topic': LaunchConfiguration('image_topic'),
            }],
        ),
    ])
