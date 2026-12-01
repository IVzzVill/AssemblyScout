from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    IncludeLaunchDescription,
    TimerAction,
    AppendEnvironmentVariable,
)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    package = Path(get_package_share_directory('robot_description'))
    ros_gz_sim = Path(get_package_share_directory('ros_gz_sim'))
    model = (package / 'urdf' / 'robot.urdf').read_text()
    use_joystick = LaunchConfiguration('use_joystick')
    use_rviz = LaunchConfiguration('use_rviz')
    arrange_windows = LaunchConfiguration('arrange_windows')
    use_autonomy = LaunchConfiguration('use_autonomy')
    use_line_vision = LaunchConfiguration('use_line_vision')
    calibration_station_1 = LaunchConfiguration('calibration_station_1')
    enable_arm = LaunchConfiguration('enable_arm')

    gazebo_resources = AppendEnvironmentVariable(
        'GZ_SIM_RESOURCE_PATH', str(package.parent)
    )
    gazebo_gui_plugins = AppendEnvironmentVariable(
        'GZ_GUI_PLUGIN_PATH', str(package.parent.parent / 'lib')
    )

    # Gazebo puede conservar un servidor si una ventana se cerró fuera del
    # lanzamiento. Antes de arrancar una demostración, termina únicamente las
    # instancias "gz sim" previas y da un instante al sistema para liberarlas.
    # Así el mundo siempre parte del SDF base, sin cajas ni poses de una sesión
    # anterior.
    close_previous_simulation = ExecuteProcess(
        cmd=['bash', '-c', "pkill -f '[g]z sim' || true"],
        output='screen',
    )

    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            str(ros_gz_sim / 'launch' / 'gz_sim.launch.py')
        ),
        launch_arguments={'gz_args': f"-r {package / 'worlds' / 'inspection_cell.sdf'}"}.items(),
    )

    robot_state_publisher = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        parameters=[{
            'robot_description': model,
            'use_sim_time': True,
        }],
        output='screen',
    )

    spawn_robot = Node(
        package='ros_gz_sim',
        executable='create',
        arguments=[
            '-name', 'assemblyscout',
            '-topic', 'robot_description',
            '-x', '0.350',
            '-y', '-0.100',
            '-Y', '0.000',
            '-z', '0.0135',
        ],
        output='screen',
    )

    bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        arguments=[
            '/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock',
            '/assemblyscout/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist',
            '/odom@nav_msgs/msg/Odometry[gz.msgs.Odometry',
            '/joint_states@sensor_msgs/msg/JointState[gz.msgs.Model',
            '/tf@tf2_msgs/msg/TFMessage[gz.msgs.Pose_V',
            '/assemblyscout/range/front/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan',
            '/assemblyscout/range/left/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan',
            '/assemblyscout/range/right/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan',
            '/assemblyscout/safety/status@std_msgs/msg/String]gz.msgs.StringMsg',
            '/assemblyscout/mission/status@std_msgs/msg/String]gz.msgs.StringMsg',
            '/assemblyscout/arm/turret_position@std_msgs/msg/Float64]gz.msgs.Double',
            '/assemblyscout/arm/shoulder_position@std_msgs/msg/Float64]gz.msgs.Double',
            '/assemblyscout/arm/elbow_position@std_msgs/msg/Float64]gz.msgs.Double',
        ],
        output='screen',
    )

    joystick = Node(
        package='joy',
        executable='game_controller_node',
        name='ps4_driver',
        parameters=[{
            'deadzone': 0.05,
            'autorepeat_rate': 20.0,
        }],
        condition=IfCondition(use_joystick),
        output='screen',
    )

    teleop = Node(
        package='assemblyscout_teleop',
        executable='ps4_teleop',
        parameters=[{
            'axis_forward': 5,
            'axis_reverse': 4,
            'axis_angular': 2,
            'max_linear': 0.40,
            'max_angular': 2.00,
            'input_deadzone': 0.15,
            'timeout_sec': 0.5,
            'cmd_vel_topic': '/assemblyscout/cmd_vel_raw',
        }],
        condition=IfCondition(use_joystick),
        output='screen',
    )

    safety_gate = Node(
        package='assemblyscout_teleop',
        executable='safety_gate',
        parameters=[{
            'input_topic': '/assemblyscout/cmd_vel_raw',
            'output_topic': '/assemblyscout/cmd_vel',
            'detection_distance': 0.18,
            'obstacle_distance': 0.09,
        }],
        output='screen',
    )

    base_image_bridge = Node(
        package='ros_gz_image',
        executable='image_bridge',
        arguments=['/assemblyscout/base/camera/image'],
        condition=IfCondition(use_line_vision),
        output='screen',
    )

    inspection_image_bridge = Node(
        package='ros_gz_image',
        executable='image_bridge',
        arguments=['/assemblyscout/arm/camera/image'],
        condition=IfCondition(use_autonomy),
        output='screen',
    )

    inspection_reporter = Node(
        package='assemblyscout_autonomy',
        executable='inspection_reporter',
        condition=IfCondition(use_autonomy),
        output='screen',
    )

    report_chat = Node(
        package='assemblyscout_autonomy',
        executable='report_chat',
        condition=IfCondition(use_autonomy),
        output='screen',
    )

    line_vision = Node(
        package='assemblyscout_autonomy',
        executable='line_vision',
        condition=IfCondition(use_line_vision),
        output='screen',
    )

    line_debug_view = Node(
        package='rqt_image_view',
        executable='rqt_image_view',
        # RQT guarda la distribución anterior de ventanas. Al limpiar esa
        # configuración el visor arranca como una única ventana de diagnóstico
        # y no restaura un panel vacío adicional.
        arguments=['--clear-config', '/assemblyscout/vision/debug_image'],
        condition=IfCondition(use_line_vision),
        output='screen',
    )

    mission_controller = Node(
        package='assemblyscout_autonomy',
        executable='mission_controller',
        parameters=[{
            'use_sim_time': True,
            'calibration_station_1': calibration_station_1,
            'enable_arm': enable_arm,
        }],
        condition=IfCondition(use_autonomy),
        output='screen',
    )

    rviz = Node(
        package='rviz2',
        executable='rviz2',
        arguments=[
            '-d', str(package / 'rviz' / 'display.rviz'),
            '-f', 'odom',
        ],
        parameters=[{'use_sim_time': True}],
        condition=IfCondition(use_rviz),
        output='screen',
    )

    window_arranger = TimerAction(
        period=3.0,
        actions=[
            ExecuteProcess(
                cmd=[
                    'bash',
                    str(package / 'scripts' / 'arrange_windows.sh'),
                ],
                output='screen',
            ),
        ],
        condition=IfCondition(arrange_windows),
    )

    start_fresh_simulation = TimerAction(
        period=1.0,
        actions=[
            gazebo,
            robot_state_publisher,
            spawn_robot,
            bridge,
            joystick,
            teleop,
            safety_gate,
            base_image_bridge,
            inspection_image_bridge,
            line_vision,
            line_debug_view,
            mission_controller,
            inspection_reporter,
            report_chat,
            rviz,
            window_arranger,
        ],
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            'use_joystick',
            default_value='true',
            description='Inicia el mando PS4 y la teleoperación',
        ),
        DeclareLaunchArgument(
            'use_rviz',
            default_value='true',
            description='Inicia RViz junto con Gazebo',
        ),
        DeclareLaunchArgument(
            'arrange_windows',
            default_value='true',
            description='Acomoda Gazebo y RViz en mitades de la pantalla',
        ),
        DeclareLaunchArgument(
            'use_line_vision',
            default_value='true',
            description='Inicia la cámara del chasis y el diagnóstico negro/azul',
        ),
        DeclareLaunchArgument(
            'use_autonomy',
            default_value='false',
            description='Ejecuta la misión automática; úsalo sin teleoperación',
        ),
        DeclareLaunchArgument(
            'calibration_station_1',
            default_value='false',
            description='Se detiene en estación 1 y deja el brazo libre para ajustar sus tres juntas',
        ),
        DeclareLaunchArgument(
            'enable_arm',
            default_value='true',
            description='Mantiene el brazo sin órdenes durante la navegación',
        ),
        gazebo_resources,
        gazebo_gui_plugins,
        close_previous_simulation,
        start_fresh_simulation,
    ])
