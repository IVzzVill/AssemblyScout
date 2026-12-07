# AssemblyScout — Teleoperación

El paquete de teleoperación permite controlar la base de AssemblyScout mediante un mando PS4 durante la preparación y las pruebas del sistema.

## Controles

| Control | Función |
|---|---|
| R2 | Avance |
| L2 | Retroceso |
| Stick derecho horizontal | Giro |

El nodo `ps4_teleop` recibe mensajes `sensor_msgs/msg/Joy` del tópico `/joy` y publica velocidades `geometry_msgs/msg/Twist`. Los índices del mando, los límites de velocidad y el tópico de salida son configurables. El nodo envía velocidad cero al soltar los controles o cuando dejan de recibirse mensajes válidos.

## Prueba del mando

```bash
source /opt/ros/jazzy/setup.bash
ros2 run joy game_controller_node --ros-args -p deadzone:=0.05 -p autorepeat_rate:=20.0
```

En otra terminal:

```bash
source /opt/ros/jazzy/setup.bash
ros2 topic echo /joy --once --flow-style
```

## Ejecución con Turtlesim

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_teleop ps4_turtlesim.launch.py
```

Para usar el mando en Gazebo, consulta la [guía del modelo y simulación](../robot_description/README.md).

[Ver demostración con control PS4](https://drive.google.com/file/d/1dwj4O0xD4h5nkd6FfjZFCcKPgAALWCe_/view?usp=sharing)
