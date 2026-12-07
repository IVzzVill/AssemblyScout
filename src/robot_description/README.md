# AssemblyScout — Modelo y simulación

Este paquete reúne la descripción del robot, sus mallas, el circuito de inspección y los archivos de lanzamiento para Gazebo Harmonic y RViz en ROS 2 Jazzy.

## Contenido

- `urdf/robot.urdf`: estructura, articulaciones, sensores y plugins del robot.
- `meshes/`: geometría visual del chasis, las ruedas y los componentes.
- `worlds/inspection_cell.sdf`: entorno con ruta y estaciones de inspección.
- `launch/display.launch.py`: visualización del modelo en RViz.
- `launch/gazebo.launch.py`: simulación y herramientas de operación.
- `rviz/display.rviz`: configuración de visualización.

El modelo utiliza una base diferencial con dos ruedas motrices y un brazo de torreta, hombro y codo. La simulación incluye cámaras, sensores de proximidad, estaciones de inspección y paneles de control.

## Parámetros del modelo

| Parámetro | Valor |
|---|---:|
| Masa del chasis sin ruedas motrices | 2.2407514 kg |
| Masa de cada rueda | 0.0193581 kg |
| Radio de las ruedas | 0.030 m |
| Separación entre ruedas | 0.178095 m |
| Radio de cada apoyo esférico | 0.0079375 m |

Las mallas exportadas en milímetros se representan en metros con escala `0.001`. El sistema de coordenadas sigue la convención ROS: X hacia el frente, Y hacia la izquierda y Z hacia arriba.

## Compilación

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
colcon build --packages-select assemblyscout_teleop robot_description --symlink-install
source install/setup.bash
```

## Simulación

```bash
ros2 launch robot_description gazebo.launch.py
```

Para ejecutar el recorrido autónomo sin joystick ni RViz:

```bash
ros2 launch robot_description gazebo.launch.py use_joystick:=false use_rviz:=false arrange_windows:=false use_autonomy:=true enable_arm:=true
```

El panel de Gazebo permite consultar proximidad, colocar obstáculos y seleccionar variantes de las piezas. La documentación de navegación y reportes está en [assemblyscout_autonomy](../assemblyscout_autonomy/README.md).

## Visualización en RViz

```bash
ros2 launch robot_description display.launch.py
```

El modelo simulado representa la geometría y el comportamiento general del sistema; las condiciones de contacto y los dispositivos físicos pueden diferir de la simulación.
