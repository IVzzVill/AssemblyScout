# Robot físico

Este paquete no participa en la simulación. Reúne los componentes comprobados
en la Raspberry Pi: ESP32, mando PS4, cámaras C920 y Yuji, visor web y el
puente del brazo físico. No inicia Gazebo, RViz ni la autonomía completa.

## Arranque

En la Raspberry Pi:

```bash
cd ~/AssemblyScout
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical physical_robot.launch.py
```

El launch inicia el puente serial del ESP32, el filtro EKF de `robot_localization`,
teleoperación PS4, las dos cámaras USB y `web_video_server`. La base permanece
detenida hasta recibir una orden del mando; además, el watchdog del ESP32 detiene
motores si la comunicación se interrumpe.

Instala una vez el filtro en cada equipo físico:

```bash
sudo apt update
sudo apt install -y ros-jazzy-robot-localization
```

## Tópicos y visor

| Componente | Tópico ROS | Uso |
|---|---|---|
| C920 | `/assemblyscout/base/camera/image` | Navegación |
| Yuji | `/assemblyscout/arm/camera/image` | Inspección |
| ESP32 | `/physical/esp32_state` | Encoders, distancias e IMU cruda |
| IMU BMI270 | `/imu/data` | Aceleración y velocidad angular |
| Odometría de encoders | `/physical/odom` | Fuente de avance y giro de ruedas |
| Odometría filtrada | `/odometry/filtered` | Fusión oficial de encoders y BMI270 |

Las imágenes se ven desde otro equipo de la red:

```text
http://<IP_RASPBERRY>:8080/stream_viewer?topic=/assemblyscout/base/camera/image
http://<IP_RASPBERRY>:8080/stream_viewer?topic=/assemblyscout/arm/camera/image
```

## Estado físico

Funcionan la comunicación Raspberry–ESP32, motores, mando PS4, encoders, IMU
BMI270, la odometría fusionada con el EKF estándar, C920, Yuji y el envío de
posiciones a los tres MG995. Los sensores frontal y derecho reportan distancia;
el izquierdo no forma parte del alcance físico. Quedan pendientes la captura
persistentemente asociada a inspecciones físicas y la autonomía completa sobre
el robot real.
