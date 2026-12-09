"""C920 + visor de lógica; drive:=true habilita el puente físico en pausa."""
import os
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, RegisterEventHandler, OpaqueFunction
from launch.conditions import IfCondition
from launch.events import Shutdown
from launch.event_handlers import OnProcessExit
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def start_nodes(context):
    camera = Node(package='usb_cam', executable='usb_cam_node_exe', name='line_camera',
                  parameters=[{'video_device': os.path.realpath(LaunchConfiguration('camera').perform(context)), 'camera_name': 'c920_line',
                               'pixel_format': LaunchConfiguration('camera_format'), 'image_width': 320, 'image_height': 240,
                               'framerate': ParameterValue(LaunchConfiguration('camera_fps'), value_type=float),
                               'io_method': 'mmap'}],
                  remappings=[('image_raw', '/assemblyscout/base/camera/image')], output='screen',
                  respawn=True, respawn_delay=2.0)
    viewer = Node(package='assemblyscout_physical', executable='line_preview',
                  parameters=[{key: ParameterValue(LaunchConfiguration(key), value_type=kind)
                               for key, kind in [('drive', bool), ('speed', float),
                                                 ('auto_inspection', bool),
                                                 ('calibration_mode', bool),
                                                 ('final_turn_direction', int),
                                                 ('station1_delay', float), ('station2_delay', float),
                                                 ('final_delay', float),
                                                 ('station1_distance', float), ('station2_distance', float)]}], output='screen')
    inspection_camera = Node(package='usb_cam', executable='usb_cam_node_exe',
                  name='inspection_camera', condition=IfCondition(LaunchConfiguration('drive')),
                  parameters=[{'video_device': os.path.realpath(LaunchConfiguration('yuji_device').perform(context)),
                               'camera_name': 'yuji_inspection', 'pixel_format': LaunchConfiguration('yuji_format'),
                               'image_width': 640, 'image_height': 360, 'framerate': 15.0,
                               'io_method': 'mmap'}],
                  remappings=[('image_raw', '/assemblyscout/arm/camera/image')], output='screen',
                  respawn=True, respawn_delay=2.0)
    bridge = Node(package='assemblyscout_hardware', executable='esp32_bridge',
                  condition=IfCondition(LaunchConfiguration('drive')),
                  parameters=[{'transport': 'serial', 'serial_port': LaunchConfiguration('serial_port'),
                               'command_topic': '/physical/line/cmd_vel', 'enable_arm': True,
                               'use_imu_heading': True, 'imu_yaw_weight': 0.35,
                               'max_linear_mps': 0.085, 'max_angular_radps': 0.35}], output='screen')
    transfer = Node(package='assemblyscout_physical', executable='photo_transfer',
                    condition=IfCondition(LaunchConfiguration('drive')), output='screen')
    return [
        *[RegisterEventHandler(OnProcessExit(target_action=node,
               on_exit=[EmitEvent(event=Shutdown(reason='Componente de seguimiento cerrado'))]))
          for node in (viewer, bridge)],
        camera, inspection_camera, bridge, viewer, transfer,
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('camera', default_value='/dev/v4l/by-id/usb-046d_HD_Pro_Webcam_C920-video-index0'),
        DeclareLaunchArgument('camera_fps', default_value='15.0'),
        DeclareLaunchArgument('camera_format', default_value='mjpeg2rgb'),
        DeclareLaunchArgument('yuji_device', default_value='/dev/v4l/by-id/usb-Web_Camera_Web_Camera_202604081837-video-index0'),
        DeclareLaunchArgument('yuji_format', default_value='mjpeg2rgb'),
        DeclareLaunchArgument('drive', default_value='false'),
        DeclareLaunchArgument('auto_inspection', default_value='true'),
        DeclareLaunchArgument('calibration_mode', default_value='false'),
        DeclareLaunchArgument('final_turn_direction', default_value='-1'),
        DeclareLaunchArgument('serial_port', default_value='/dev/ttyUSB0'),
        DeclareLaunchArgument('speed', default_value='0.037'),
        DeclareLaunchArgument('station1_delay', default_value='1.5'),
        DeclareLaunchArgument('station2_delay', default_value='3.0'),
        DeclareLaunchArgument('final_delay', default_value='18.0'),
        DeclareLaunchArgument('station1_distance', default_value='0.12'),
        DeclareLaunchArgument('station2_distance', default_value='0.12'),
        OpaqueFunction(function=start_nodes),
    ])
