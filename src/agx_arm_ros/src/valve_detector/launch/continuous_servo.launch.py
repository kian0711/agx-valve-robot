"""Servo calculations only; hardware output remains gated by the driver."""
import importlib.util
from pathlib import Path
import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import OpaqueFunction, DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def setup(context):
    root = Path(get_package_share_directory('agx_arm_moveit'))
    spec = importlib.util.spec_from_file_location('agx_servo_builder', root/'launch/_moveit_config_builder.py')
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    config = builder.build_moveit_config(context)
    with open(Path(get_package_share_directory('valve_detector'))/'config/continuous_servo.yaml') as file:
        servo = yaml.safe_load(file)
    name = LaunchConfiguration('servo_name').perform(context)
    output = LaunchConfiguration('output_topic').perform(context)
    servo.update(command_out_topic=output,
                 cartesian_command_in_topic=f'/{name}/delta_twist_cmds',
                 joint_command_in_topic=f'/{name}/delta_joint_cmds',status_topic=f'/{name}/status')
    return [Node(package='moveit_servo',executable='servo_node_main',name=name,output='screen',
                 parameters=[config.robot_description,config.robot_description_semantic,
                             {'moveit_servo':servo}])]


def generate_launch_description():
    from agx_studio_common.site_config import load_site
    site = load_site()
    return LaunchDescription([
        DeclareLaunchArgument('namespace',default_value=''),
        DeclareLaunchArgument('arm_type',default_value=site.arm_type),
        DeclareLaunchArgument('effector_type',default_value=site.effector_type),
        DeclareLaunchArgument('revo2_type',default_value='left'),
        DeclareLaunchArgument('tcp_offset',default_value='[0.0,0.0,0.0,0.0,0.0,0.0]'),
        DeclareLaunchArgument('initial_positions_file',default_value=''),
        DeclareLaunchArgument('servo_name',default_value='agx_servo'),
        DeclareLaunchArgument('output_topic',default_value='/agx_servo/trajectory'),
        OpaqueFunction(function=setup),
    ])
