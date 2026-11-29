# AssemblyScout

**Plataforma móvil para inspección visual multivista en una celda de ensamble.**

AssemblyScout desarrolla una base móvil con brazo posicionador para acercar una
cámara a puntos de inspección. La simulación actual representa una celda de
prueba con dos estaciones, una banda estática que las conecta y sensores de
proximidad para validar la circulación antes de llevar el diseño al robot
físico.

## Objetivo del proyecto

El objetivo es que el robot se desplace entre estaciones, se detenga de forma
segura, coloque la cámara de detalle en vistas definidas y conserve la
evidencia de la inspección. La primera pieza de trabajo es un conjunto de freno
impreso en 3D; sus modelos CAD definitivos sustituirán los elementos temporales
actuales de la simulación.

La inspección evaluará solamente aspectos exteriores visibles: presencia,
posición y orientación aparente de los componentes. Los resultados previstos
son:

- **Conforme en los puntos inspeccionados**
- **Anomalía detectada**
- **Inspección inconclusa**

Una zona oculta o una imagen insuficiente no prueba ni ausencia ni
conformidad. El proyecto no pretende verificar propiedades internas, fuerza,
torque o continuidad eléctrica.

## Estado actual

### Implementado y probado en simulación

- Base móvil diferencial con dos ruedas, URDF, RViz y Gazebo Harmonic.
- Teleoperación PS4 para avance, retroceso y giro.
- Brazo dinámico con torreta, hombro y codo, conservando su postura inicial y
  respuesta física al movimiento de la base. El panel independiente permite
  regresar a reposo y usar las posturas iniciales de Estación 1 y Estación 2.
- Dos cámaras virtuales activas: Logitech C920 en el chasis para observar el
  entorno y Yuju 14684 en el brazo como cámara de detalle.
- Celda de inspección con dos estaciones elevadas, marcas de ruta y una banda
  estática en forma de Z que conecta las estaciones sin cubrir las superficies
  de inspección.
- Piezas STL centradas en cada estación, con variantes **Correcta**, **Error 1**
  y **Error 2** que se seleccionan desde el panel de Gazebo.
- Tres sensores láser simulados: frontal, izquierdo y derecho.
- Panel de proximidad en Gazebo que muestra por sensor una distancia real,
  estado libre/cerca/obstáculo y permite insertar cajas de prueba.
- Monitor de proximidad: muestra las lecturas frontales y laterales sin alterar
  por ahora la teleoperación ni el seguimiento automático. La estrategia de
  evitar o detener ante obstáculos se añadirá tras validar la ruta física.
- Comunicación entre ROS 2, Gazebo, el control y RViz. Cada lanzamiento inicia
  desde el mundo base, sin conservar obstáculos ni posiciones de una sesión
  anterior.
- Navegación automática opcional en simulación: la cámara baja del chasis
  detecta exclusivamente la cinta azul, centra la base y reduce la velocidad
  en curvas. La ruta usa rectas y arcos graduales para mantener la cinta dentro
  del campo de visión. Las sombras y las marcas rojas de estación no cuentan
  como ruta. La velocidad de referencia actual es 0.065 m/s.
- Imagen de depuración de visión: muestra la zona del piso analizada, la cinta
  aceptada y los centros que alimentan al controlador.

La vista de inspección prevista es una por estación. Las posturas actuales son
aproximaciones de simulación y se validarán con el asesor y el montaje físico.

### Pendiente

- Habilitar la parada del recorrido al detectar cada marca roja de estación.
- Mover el brazo sólo después de detener la base y validar las posturas de
  inspección de Estación 1 y Estación 2.
- Guardar una captura por estación con fecha y analizar si la pieza está
  conforme o presenta una anomalía visible.
- Llevar el sistema a la Raspberry Pi y mover la base física con PS4.
- Integrar motores, encoders, sensores de proximidad y seguridad física.
- Conectar y probar los tres MG995 con alimentación independiente.

## Arquitectura de comunicación actual via teleop

```text
Control PS4
   │  /joy
   ▼
ps4_teleop
   │  /assemblyscout/cmd_vel_raw
   ▼
safety_gate ◄── sensores láser frontal, izquierdo y derecho
   │  /assemblyscout/cmd_vel
   ▼
ros_gz_bridge
   ▼
Gazebo: control diferencial, odometría y estados articulares
   │
   ├── /odom, /joint_states, /tf ──► RViz
   └── /assemblyscout/safety/status ──► Panel Proximidad de Gazebo
```

El nodo `safety_gate` es el único que entrega velocidad al control diferencial.
Conserva el paro por ausencia de una orden reciente y publica el estado de los
sensores, sin modificar todavía la velocidad por proximidad.

## Ejecución

Desde la raíz del workspace:

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch robot_description gazebo.launch.py
```

El lanzamiento abre Gazebo, RViz y la teleoperación con PS4. Para iniciar sin
RViz o sin acomodar las ventanas:

```bash
ros2 launch robot_description gazebo.launch.py use_rviz:=false arrange_windows:=false
```

Para demostrar el seguimiento automático de la cinta azul sin mezclar órdenes del mando PS4:

```bash
ros2 launch robot_description gazebo.launch.py use_joystick:=false use_autonomy:=true
```

Los controles actuales son:

- **R2:** avanzar
- **L2:** retroceder
- **Stick derecho horizontal:** girar
- **Controles sueltos:** velocidad cero

Para probar detección sin modificar el mundo, usa el botón **Añadir caja** del
panel **Proximidad** de Gazebo. La caja es un obstáculo físico: la distancia que
muestra cada sensor procede de su lectura láser, no de una distancia fijada en
la interfaz.

## Organización del repositorio

```text
AssemblyScout/
├── README.md
└── src/
    ├── assemblyscout_hardware/ # Puente preparado para ESP32 y pruebas físicas
    ├── assemblyscout_teleop/   # Control PS4 y filtro de seguridad
    ├── assemblyscout_autonomy/ # Visión y seguimiento automático de la ruta
    └── robot_description/     # URDF, mallas, mundos, launch, RViz y Gazebo
```

Los README internos conservan la documentación técnica y las evidencias de las
entregas anteriores:

- [Teleoperación con PS4](src/assemblyscout_teleop/README.md)
- [Modelo del robot, RViz y Gazebo](src/robot_description/README.md)

## Tecnologías actuales

- Ubuntu 24.04
- ROS 2 Jazzy
- Python
- URDF y SDF
- Gazebo Harmonic y `ros_gz`
- RViz
- SolidWorks
- Control PS4

## Autor

Ivan Vazquez Villar
