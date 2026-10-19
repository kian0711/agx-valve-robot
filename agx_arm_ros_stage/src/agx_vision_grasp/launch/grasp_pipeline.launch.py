from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    params = DeclareLaunchArgument(
        'params_file',
        default_value=PathJoinSubstitution([
            FindPackageShare('agx_vision_grasp'), 'config', 'grasp_pipeline.yaml'
        ]),
        description='YAML parameters for the vision-to-MoveIt pipeline',
    )
    allow_motion = DeclareLaunchArgument(
        'allow_motion', default_value='false',
        description='Allow MoveIt to execute arm trajectories (false is safe default)',
    )
    return LaunchDescription([
        params,
        allow_motion,
        Node(
            package='agx_vision_grasp',
            executable='vision_grasp_pipeline',
            name='vision_grasp_pipeline',
            output='screen',
            parameters=[LaunchConfiguration('params_file'), {
                'allow_motion': LaunchConfiguration('allow_motion'),
            }],
        ),
    ])
