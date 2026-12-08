# AssemblyScout — Sistema físico

Este paquete integra el seguimiento de ruta, la captura de imágenes, el gemelo digital y los reportes del robot físico.

## Componentes

- Raspberry Pi con ROS 2 Jazzy y conexión a la red local.
- ESP32 con el firmware de AssemblyScout y conexión serial USB.
- Cámara Logitech C920 para navegación y cámara Yuji para inspección.
- Encoders, IMU BMI270 y sensores de proximidad frontal y derecho.
- Computadora con Gazebo, Ollama y Qwen para visualización y análisis.

## Preparación

Instala las dependencias y compila el espacio de trabajo:

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src/assemblyscout_hardware src/assemblyscout_physical src/assemblyscout_autonomy src/assemblyscout_teleop --ignore-src -r -y
colcon build --packages-up-to assemblyscout_physical --symlink-install
source install/setup.bash
```

Comprueba los identificadores de las cámaras y del puerto serial:

```bash
v4l2-ctl --list-devices
ls -l /dev/v4l/by-id/
ls -l /dev/serial/by-id/
```

Mantén libre el área de movimiento y supervisa el robot y el brazo durante las pruebas. El firmware de la ESP32 puede ordenar la posición HOME al reiniciarse.

## Recorrido autónomo

En la Raspberry:

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical line_follow.launch.py drive:=true
```

El sistema inicia pausado. Presiona **Espacio** en la ventana de seguimiento para iniciar o pausar, y **Q** para cerrar. Las dos primeras marcas activan las inspecciones; la tercera señala el final del recorrido. El brazo vuelve a HOME después de cada captura.

Para ajustar los dispositivos, pasa los argumentos `camera:=/dev/videoX`, `yuji_device:=/dev/videoY` y `serial_port:=/dev/ttyUSB0`. Sin `drive:=true`, el sistema abre la vista de la cámara sin habilitar el puente de la base.

## Gemelo digital

En la computadora:

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical digital_twin.launch.py
```

El gemelo utiliza los datos disponibles del robot y muestra en Gazebo el recorrido, las estaciones y las lecturas de proximidad. La Raspberry y la computadora deben comunicarse en la misma red ROS.

## Capturas y reportes

El robot guarda las capturas de inspección y las transfiere a la computadora. La Raspberry utiliza el archivo local `~/.config/assemblyscout/photo_transfer.json`, con la dirección del receptor, el puerto y el token compartido. El receptor utiliza un archivo `.receiver_token` dentro del directorio de capturas. Conserva el token fuera del repositorio y utiliza la transferencia HTTP en una red confiable.

En la computadora, con Ollama activo y `qwen3-vl:2b-instruct` instalado:

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical physical_assistant.launch.py \
  capture_dir:=/ruta/a/capturas \
  receiver_bind:=IP_DE_LA_COMPUTADORA
```

Ajusta la carpeta y la IP al equipo. El puerto predeterminado del receptor es 8765. Las imágenes de una misma vuelta comparten un identificador y se presentan juntas en el reporte. El botón Ver último reporte abre las capturas y los resultados disponibles; el análisis puede aparecer como pendiente hasta que Qwen responda.

El agente de inspección visual utiliza una arquitectura híbrida. Qwen3-VL analiza individualmente cada captura y genera una respuesta JSON con la presencia de marcas rojas y azules, la visibilidad del ensamble y una observación descriptiva. Un algoritmo determinista en Python establece la categoría y criticidad mediante reglas específicas para cada celda.

Las imágenes de referencia se conservan como evidencia del desarrollo y para la evaluación experimental, pero no se utilizan directamente durante la inferencia de V3. Los resultados automáticos son preliminares y requieren revisión del operador.

## Modo manual y calibración

Para iniciar la operación manual con el mando PS4:

```bash
ros2 launch assemblyscout_physical physical_robot.launch.py
```

Para ajustar las posiciones del brazo durante una inspección:

```bash
ros2 launch assemblyscout_physical line_follow.launch.py drive:=true calibration_mode:=true
```

En otra terminal, inicia `ros2 run assemblyscout_physical station_calibrator`. Las posiciones se guardan en `~/.config/assemblyscout/inspection_poses.json` en el equipo que ejecuta el robot. Los servos no cuentan con medición de posición; supervisa su movimiento y confirma visualmente que hayan terminado antes de continuar.

La posición HOME configurada es torreta 90°, hombro 120° y codo 180°. El detalle del firmware y las conexiones está en [assemblyscout_hardware](../assemblyscout_hardware/README.md).
