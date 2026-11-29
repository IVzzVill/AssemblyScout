# Robot físico

Este paquete no participa en la simulación. Reúne los componentes comprobados
en la Raspberry Pi: ESP32, mando PS4, cámaras C920 y Yuji, y visor web. No
inicia Gazebo, RViz, autonomía ni el brazo.

## Arranque

En la Raspberry Pi:

```bash
cd ~/AssemblyScout
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical physical_robot.launch.py
```

El launch inicia el puente serial del ESP32, teleoperación PS4, las dos cámaras
USB y `web_video_server`. La base permanece detenida hasta recibir una orden
del mando; además, el watchdog del ESP32 detiene motores si la comunicación se
interrumpe.

## Tópicos y visor

| Componente | Tópico ROS | Uso |
|---|---|---|
| C920 | `/assemblyscout/base/camera/image` | Navegación |
| Yuji | `/assemblyscout/arm/camera/image` | Inspección |
| ESP32 | `/physical/esp32_state` | Encoders y distancias |
| Odometría | `/physical/odom` | Posición estimada de la base |

Las imágenes se ven desde otro equipo de la red:

```text
http://<IP_RASPBERRY>:8080/stream_viewer?topic=/assemblyscout/base/camera/image
http://<IP_RASPBERRY>:8080/stream_viewer?topic=/assemblyscout/arm/camera/image
```

## Estado físico

Funcionan la comunicación Raspberry–ESP32, motores, mando PS4, encoders,
odometría, C920 y Yuji. Los sensores frontal y derecho reportan distancia; el
tercer VL53L0X está pendiente de sustitución o revisión. La IMU, el brazo con
MG995, la captura persistente de fotografías de inspección y la autonomía
física aún no forman parte de este launch.
