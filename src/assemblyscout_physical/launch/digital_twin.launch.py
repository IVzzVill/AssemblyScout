"""Escena de observación: no publica comandos hacia el robot físico."""
from pathlib import Path
import tempfile
import json
import xml.etree.ElementTree as ET

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import AppendEnvironmentVariable, DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction, SetEnvironmentVariable, TimerAction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from assemblyscout_physical.twin_scene import shorten_first_station_curve, close_return_to_start, shorten_return, route_segments


def make_scene(context):
    package = Path(get_package_share_directory('robot_description'))
    gazebo = Path(get_package_share_directory('ros_gz_sim'))
    directory = Path(tempfile.mkdtemp(prefix='assemblyscout-twin-'))
    tree = ET.parse(package / 'worlds' / 'inspection_cell.sdf')
    world = tree.getroot().find('world')
    route = world.find("model[@name='route_markings']")
    if route is not None:
        # Un factor menor deja la cinta atravesando el resguardo de la banda.
        shorten_first_station_curve(route, factor=0.9)
        shorten_return(route)
        close_return_to_start(route)
    route_file = directory / 'route.json'
    route_file.write_text(json.dumps(route_segments(route)))
    world_file = directory / 'twin_world.sdf'
    tree.write(world_file, encoding='unicode')
    model = (package / 'urdf' / 'robot.urdf').read_text()
    # Aislar todos los mandos simulados de los tópicos del robot físico.
    model = model.replace('/assemblyscout/cmd_vel', '/digital_twin/unused_cmd_vel')
    robot_file = directory / 'twin.urdf'
    robot_file.write_text(model)
    sim = IncludeLaunchDescription(PythonLaunchDescriptionSource(str(gazebo / 'launch' / 'gz_sim.launch.py')),
                                   launch_arguments={'gz_args': f'-r {world_file}'}.items())
    spawn = Node(package='ros_gz_sim', executable='create', output='screen',
                 arguments=['-world', 'assemblyscout_inspection_cell', '-name', 'assemblyscout_twin', '-file', str(robot_file),
                            '-x', LaunchConfiguration('origin_x'), '-y', LaunchConfiguration('origin_y'), '-z', '0.0135'])
    bridge = Node(package='ros_gz_bridge', executable='parameter_bridge', output='screen', arguments=[
        '/world/assemblyscout_inspection_cell/set_pose@ros_gz_interfaces/srv/SetEntityPose',
        '/assemblyscout/safety/status@std_msgs/msg/String]gz.msgs.StringMsg',
        *['/assemblyscout/arm/' + joint + '_position@std_msgs/msg/Float64]gz.msgs.Double' for joint in ('turret', 'shoulder', 'elbow')]],
        remappings=[('/assemblyscout/safety/status', '/digital_twin/proximity')] + [('/assemblyscout/arm/' + joint + '_position', '/digital_twin/arm/' + joint) for joint in ('turret', 'shoulder', 'elbow')])
    twin = Node(package='assemblyscout_physical', executable='digital_twin', output='screen',
                parameters=[{'origin_x': LaunchConfiguration('origin_x'), 'origin_y': LaunchConfiguration('origin_y'),
                             'origin_yaw': LaunchConfiguration('origin_yaw'), 'route_file': str(route_file), 'station2_gain': 1.2}])
    return [SetEnvironmentVariable('GZ_PARTITION', 'assemblyscout_digital_twin'),
            AppendEnvironmentVariable('GZ_SIM_RESOURCE_PATH', str(package.parent)),
            AppendEnvironmentVariable('GZ_GUI_PLUGIN_PATH', str(package.parent.parent / 'lib')), sim, bridge,
            TimerAction(period=3.0, actions=[spawn, twin])]


def generate_launch_description():
    return LaunchDescription([DeclareLaunchArgument('origin_x', default_value='0.35'),
                              DeclareLaunchArgument('origin_y', default_value='-0.10'),
                              DeclareLaunchArgument('origin_yaw', default_value='0.0'),
                              OpaqueFunction(function=make_scene)])
