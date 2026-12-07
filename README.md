# AssemblyScout

**Plataforma móvil para inspección visual de ensambles automotrices.**

AssemblyScout integra navegación autónoma, un brazo posicionador, cámaras y sensores de proximidad para recorrer un circuito e inspeccionar dos celdas. El sistema combina un robot físico con una escena digital en ROS 2 y Gazebo, y utiliza Qwen para apoyar la interpretación de las capturas.

## Funciones principales

- Seguimiento de una ruta marcada y detección de estaciones.
- Inspección visual mediante una cámara montada en un brazo de tres articulaciones.
- Supervisión de proximidad y navegación con encoders e IMU.
- Visualización de la operación en un gemelo digital.
- Reportes de inspección y consulta local con Qwen y Ollama.
- Simulación en Gazebo y teleoperación con control PS4.

## Demostraciones

- [Simulación en Gazebo](https://drive.google.com/file/d/11u15mEGWPBkrLcIyDkI6I5gv2Fv5IvE5/view?usp=sharing)
- [Recorrido del robot físico](https://drive.google.com/file/d/136FLl8XJclUAoyQqi0SfVAoPwxY9jFoY/view?usp=sharing)
- [Teleoperación con control PS4](https://drive.google.com/file/d/1dwj4O0xD4h5nkd6FfjZFCcKPgAALWCe_/view?usp=sharing)

## Componentes

| Componente | Función |
|---|---|
| Raspberry Pi 5 | Control del robot, cámaras y transferencia de imágenes |
| ESP32 y controladores Cytron | Motores, brazo y adquisición de sensores |
| Cámara Logitech C920 | Detección de la ruta y las marcas de estación |
| Cámara Yuji y brazo | Captura de imágenes de inspección |
| Encoders e IMU BMI270 | Estimación de desplazamiento y orientación |
| Sensores frontal y derecho | Supervisión de proximidad |
| Computadora con Ollama y Qwen | Análisis local y consulta de reportes |

## Inicio rápido

Compila los paquetes desde el espacio de trabajo:

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
colcon build --symlink-install
source install/setup.bash
```

### Simulación

```bash
ros2 launch robot_description gazebo.launch.py use_joystick:=false use_rviz:=false arrange_windows:=false use_autonomy:=true enable_arm:=true
```

### Robot físico

En la Raspberry, con los dispositivos conectados y el espacio de trabajo compilado:

```bash
source /opt/ros/jazzy/setup.bash
source ~/assemblyscout_ws/install/setup.bash
ros2 launch assemblyscout_physical line_follow.launch.py drive:=true
```

El recorrido inicia pausado. En la ventana de seguimiento, presiona **Espacio** para iniciar o pausar y **Q** para cerrar.

### Gemelo digital

En la computadora, con el robot físico conectado a la red ROS:

```bash
source /opt/ros/jazzy/setup.bash
source ~/assemblyscout_ws/install/setup.bash
ros2 launch assemblyscout_physical digital_twin.launch.py
```

### Análisis y reportes físicos

El equipo de escritorio requiere Ollama y el modelo `qwen3-vl:2b-instruct`. Con Ollama activo:

```bash
ollama pull qwen3-vl:2b-instruct
ros2 launch assemblyscout_physical physical_assistant.launch.py \
  capture_dir:=/ruta/a/capturas \
  receiver_bind:=IP_DE_LA_COMPUTADORA
```

La Raspberry y la computadora deben compartir la configuración de transferencia. Las sugerencias del modelo requieren revisión del operador. Consulta la [guía del sistema físico](src/assemblyscout_physical/README.md) para la configuración, las referencias de imágenes y los pasos de operación.

## Paquetes

| Paquete | Contenido |
|---|---|
| [robot_description](src/robot_description/README.md) | Modelo, escenas y visualización en Gazebo y RViz |
| [assemblyscout_autonomy](src/assemblyscout_autonomy/README.md) | Navegación e inspección en simulación |
| [assemblyscout_hardware](src/assemblyscout_hardware/README.md) | Firmware y conexión con la base y el brazo |
| [assemblyscout_physical](src/assemblyscout_physical/README.md) | Operación física, gemelo digital y reportes |
| [assemblyscout_teleop](src/assemblyscout_teleop/README.md) | Control manual con mando PS4 |

## Tecnologías

Ubuntu 24.04 · ROS 2 Jazzy · Gazebo Harmonic · RViz · Python · OpenCV · Ollama · Qwen · SolidWorks

## Autor

Ivan Vazquez Villar
