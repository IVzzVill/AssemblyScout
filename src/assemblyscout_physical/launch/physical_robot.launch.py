"""Arranca los componentes comprobados del robot físico.

Este launch no inicia Gazebo, RViz ni la misión autónoma. Solo conecta el
hardware ya validado y deja la base detenida hasta recibir una orden del mando.
"""

from launch import LaunchDescription
import os
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory
from pathlib import Path


def physical_nodes(context):
    ekf_config = str(
        Path(get_package_share_directory('assemblyscout_physical')) /
        'config' / 'physical_ekf.yaml'
    )
    return [
        Node(
            package='assemblyscout_hardware',
            executable='esp32_bridge',
            name='esp32_bridge',
            parameters=[{
                'transport': 'serial',
                'serial_port': LaunchConfiguration('serial_port'),
                'max_linear_mps': 0.15,
                'max_angular_radps': 0.70,
                # La fusión oficial se hace en physical_ekf.
                'use_imu_heading': False,
            }],
            output='screen',
        ),
        Node(
            package='robot_localization',
            executable='ekf_node',
            name='physical_ekf',
            parameters=[ekf_config],
            condition=IfCondition(LaunchConfiguration('use_ekf')),
            output='screen',
        ),
        Node(
            package='joy',
            executable='game_controller_node',
            name='game_controller',
            parameters=[{
                'deadzone': 0.05,
                'autorepeat_rate': 20.0,
            }],
            output='screen',
        ),
        Node(
            package='assemblyscout_teleop',
            executable='ps4_teleop',
            name='ps4_teleop',
            parameters=[{
                'cmd_vel_topic': '/assemblyscout/cmd_vel',
                'max_linear': 0.10,
                'max_angular': 0.50,
            }],
            output='screen',
        ),
        Node(
            package='usb_cam',
            executable='usb_cam_node_exe',
            name='navigation_camera',
            parameters=[{
                'camera_name': 'c920_navigation',
                'frame_id': 'base_camera_link',
                'video_device': os.path.realpath(LaunchConfiguration('c920_device').perform(context)),
                'pixel_format': 'yuyv',
                'image_width': 640,
                'image_height': 480,
                'framerate': LaunchConfiguration('camera_framerate'),
                'io_method': 'mmap',
            }],
            remappings=[
                ('image_raw', '/assemblyscout/base/camera/image'),
                ('camera_info', '/assemblyscout/base/camera/camera_info'),
            ],
            output='screen',
        ),
        Node(
            package='usb_cam',
            executable='usb_cam_node_exe',
            name='inspection_camera',
            parameters=[{
                'camera_name': 'yuji_inspection',
                'frame_id': 'inspection_camera_optical_link',
                'video_device': os.path.realpath(LaunchConfiguration('yuji_device').perform(context)),
                'pixel_format': 'yuyv',
                'image_width': 640,
                'image_height': 480,
                'framerate': LaunchConfiguration('camera_framerate'),
                'io_method': 'mmap',
            }],
            remappings=[
                ('image_raw', '/assemblyscout/arm/camera/image'),
                ('camera_info', '/assemblyscout/arm/camera/camera_info'),
            ],
            output='screen',
        ),
        Node(
            package='web_video_server',
            executable='web_video_server',
            name='web_video_server',
            parameters=[{
                'address': '0.0.0.0',
                'port': LaunchConfiguration('web_port'),
            }],
            output='screen',
        ),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('serial_port', default_value='/dev/ttyUSB0'),
        DeclareLaunchArgument('use_ekf', default_value='true'),
        DeclareLaunchArgument('c920_device', default_value='/dev/v4l/by-id/usb-046d_HD_Pro_Webcam_C920-video-index0'),
        DeclareLaunchArgument('yuji_device', default_value='/dev/v4l/by-id/usb-Web_Camera_Web_Camera_202604081837-video-index0'),
        DeclareLaunchArgument('camera_framerate', default_value='15.0'),
        DeclareLaunchArgument('web_port', default_value='8080'),
        OpaqueFunction(function=physical_nodes),
    ])
