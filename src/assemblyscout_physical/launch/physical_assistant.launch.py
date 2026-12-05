"""Receptor, análisis y chat en la computadora del operador."""
import os
from pathlib import Path
import sys

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, ExecuteProcess, OpaqueFunction, RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration


def start(context):
    directory = Path(LaunchConfiguration('capture_dir').perform(context)).expanduser()
    catalog = Path(LaunchConfiguration('catalog_dir').perform(context)).expanduser()
    bind = LaunchConfiguration('receiver_bind').perform(context)
    port = LaunchConfiguration('receiver_port').perform(context)
    receiver = ExecuteProcess(cmd=[sys.executable, '-m', 'assemblyscout_physical.photo_receiver',
                                  '--directory', str(directory), '--token-file', str(directory / '.receiver_token'),
                                  '--bind', bind, '--port', port], output='screen')
    agent = ExecuteProcess(cmd=[sys.executable, '-m', 'assemblyscout_physical.physical_inspection_agent',
                               '--directory', str(directory), '--catalog', str(catalog), '--watch'], output='screen')
    chat = ExecuteProcess(cmd=[sys.executable, '-m', 'assemblyscout_physical.physical_report_chat',
                              '--directory', str(directory / 'reportes_fisicos')], output='screen')
    return [receiver, agent, chat, RegisterEventHandler(OnProcessExit(
        target_action=chat, on_exit=[EmitEvent(event=Shutdown(reason='Chat cerrado'))]))]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('capture_dir', default_value=os.path.expanduser('~/assemblyscout_capturas')),
        DeclareLaunchArgument('catalog_dir', default_value=os.path.expanduser('~/Downloads/PIEZAS')),
        DeclareLaunchArgument('receiver_bind', default_value='127.0.0.1'),
        DeclareLaunchArgument('receiver_port', default_value='8765'),
        OpaqueFunction(function=start),
    ])
