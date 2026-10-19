"""Static TF for the current eye-in-hand camera calibration.

The calibration was solved for camera_color_optical_frame -> gripper_flange
and converted using the running DaBai DC1 internal TF on 2026-09-18.
The older eye-to-hand transform remains in handeye_calibration.launch.py.

Restored from the user's supplied calibration on 2026-10-13.
This launch file is not automatically started by the Web application.
"""

from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
        Node(
            package="tf2_ros",
            executable="static_transform_publisher",
            name="handeye_gripper_to_camera_link",
            output="screen",
            arguments=[
                "--x", "0.085777106613599",
                "--y", "-0.033877382900866",
                "--z", "0.044399312533073",
                "--qx", "0.558857738263149",
                "--qy", "-0.006002354978639",
                "--qz", "0.829241671766736",
                "--qw", "0.000499923611251",
                "--frame-id", "gripper_flange",
                "--child-frame-id", "camera_link",
            ],
        ),
    ])
