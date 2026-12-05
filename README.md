# AssemblyScout

**Plataforma móvil para inspección visual multivista de ensambles automotrices.**

AssemblyScout combina una base diferencial, una cámara de navegación, un brazo
posicionador con cámara de inspección, sensores de proximidad y análisis local
de resultados. El proyecto cuenta con una simulación de extremo a extremo
concluida en ROS 2 Jazzy y Gazebo Harmonic. La integración física continúa como
la siguiente etapa del proyecto.

## Simulación concluida

La simulación completa valida este flujo:

1. La cámara baja del chasis detecta la cinta azul y guía la base por rectas y
   curvas graduales a `0.085 m/s`.
2. Las barras rojas activan una cuenta de llegada: cinco segundos para la
   celda 1 y tres para la celda 2.
3. La base se detiene, el brazo adopta la postura de inspección y la cámara
   Yuji captura cada celda durante siete segundos.
4. Cada pieza se clasifica de forma determinista por color: verde correcta,
   naranja error leve y rojo oscuro error crítico.
5. Se genera un reporte con fecha, imágenes, resultados estructurados y una
   conclusión local de Qwen cuando Ollama está disponible.
6. El chat local carga todo el historial de reportes y responde consultas sin
   pedir identificadores al operador.
7. Los sensores frontal, izquierdo y derecho evitan cajas de prueba: el robot
   rodea obstáculos reales sin perder la cinta y sólo vuelve a centrarse cuando
   los tres sensores están libres.

## Capacidades de la simulación

- Modelo diferencial de AssemblyScout con URDF, Gazebo Harmonic y RViz.
- Brazo con torreta, hombro y codo; panel de control manual y posturas de
  inspección para las dos estaciones.
- Cámara Logitech C920 virtual para navegación y cámara Yuji 14684 virtual
  para inspección.
- Dos estaciones con variantes de pieza Correcta, Error 1 y Error 2 que se
  cambian desde Gazebo.
- Panel de proximidad con lecturas reales de los tres lidar y botón para añadir
  cajas físicas de prueba.
- Evasión activa: un objeto cuenta como obstáculo sólo a `0.09 m` o menos. La
  base se retira brevemente, explora ambos lados mediante giros cortos y
  reintenta el desvío mientras exista espacio lateral.
- Imagen de depuración de visión para observar cinta detectada, orientación,
  desplazamiento y confianza.
- Reportes almacenados en `~/assemblyscout_ws/reports/`. Cada carpeta contiene
  `celda_1.png`, `celda_2.png`, `resultado.json` y `reporte.html`; `ultimo/`
  apunta al más reciente.
- Ventana **Consulta de reportes** para preguntas como “¿Qué falló en la última
  inspección?” o “¿Cuántas fallas críticas hay?”.

## Ejecución de simulación

```bash
cd ~/assemblyscout_ws
unset AMENT_PREFIX_PATH
unset COLCON_PREFIX_PATH
unset CMAKE_PREFIX_PATH
source /opt/ros/jazzy/setup.bash
colcon build --packages-select robot_description assemblyscout_autonomy assemblyscout_teleop --symlink-install
source ~/assemblyscout_ws/install/setup.bash
ros2 launch robot_description gazebo.launch.py use_joystick:=false use_rviz:=false arrange_windows:=false use_autonomy:=true enable_arm:=true
```

Para probar evasión, usa **Añadir caja** en el panel de proximidad y colócala
frente a la base dejando un lateral libre. El robot debe retirar la base,
probar un desvío y volver a seguir la cinta sin hacer una vuelta completa.

## Agente local de reportes (Ollama + Qwen)

El análisis en lenguaje natural y la ventana **Consulta de reportes** usan el
modelo local `qwen3-vl:2b-instruct` mediante Ollama. No requiere una API ni
conexión a la nube: se ejecuta en el mismo equipo que la simulación.

Instálalo una sola vez antes de iniciar la simulación:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-vl:2b-instruct
ollama serve
```

Deja `ollama serve` abierto en una terminal. En otra, ejecuta el launch de la
simulación mostrado arriba. El launch abre también **Consulta de reportes**.
Ahí puedes escribir una pregunta y presionar **Preguntar** (o `Enter`) para
consultar automáticamente todo el historial guardado, sin elegir un ID.

Durante cada recorrido, el agente recibe las dos capturas de inspección y el
resultado determinista de color. Genera una conclusión de Qwen dentro del
reporte HTML y en `resultado.json`. Después, el chat usa esos mismos reportes
para responder preguntas sobre fallas, criticidad, tendencias e inspecciones
anteriores. La clasificación oficial continúa siendo la determinista: Qwen la
explica, pero no la modifica.

Si Ollama o el modelo no están disponibles, la simulación, las capturas y los
reportes continúan funcionando; sólo se indica que la conclusión de Qwen no
está disponible y el chat no podrá generar respuestas del agente.

## Arquitectura de simulación

```text
Cámara de navegación ─► line_vision ─► mission_controller ─► cmd_vel_raw
                                                      │
Lidar frontal / izquierdo / derecho ─────────────────┤
                                                      ▼
                                               safety_gate
                                                      │
                                                      ▼
                                                 Gazebo /cmd_vel

Cámara Yuji ─► inspection_reporter ─► reports/ ─► report_chat
```

La clasificación de la simulación usa colores para que el resultado sea
repetible. Qwen complementa el reporte con una conclusión en lenguaje natural,
pero no sustituye la clasificación registrada.

## Integración física — avance del 5 de diciembre de 2026

El robot físico sigue la cinta azul, reconoce tres marcas rojas y realiza dos
inspecciones con el brazo y la cámara Yuji. En la tercera marca avanza durante
18 segundos: los primeros 5 mantiene el seguimiento de la línea y después
conserva el rumbo durante 13 segundos; se detiene y gira 90° a la derecha.
La evasión de obstáculos se ha probado en el montaje físico y sigue sujeta a
las condiciones de los sensores y la pista.

[Ver video del comportamiento físico](https://drive.google.com/file/d/136FLl8XJclUAoyQqi0SfVAoPwxY9jFoY/view?usp=sharing)

| Componente | Función |
|---|---|
| Raspberry Pi 5 | Ejecuta el control físico, las cámaras y la transferencia de capturas |
| ESP32 + Cytron | Controla los motores y el brazo; comunica sensores y encoders |
| C920 | Detecta la ruta azul y las marcas rojas |
| IMU y encoders | Contribuyen a la estimación de orientación y desplazamiento |
| Sensores frontal y derecho | Supervisan la proximidad y apoyan la evasión |
| Cámara Yuji y brazo | Capturan una imagen en cada celda y regresan a HOME |
| Computadora con Ollama y Qwen | Recibe las fotos, analiza y presenta los reportes físicos |

### Ruta automática en la Raspberry

Con los dispositivos conectados y el espacio de trabajo compilado:

```bash
cd ~/AssemblyScout
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical line_follow.launch.py drive:=true
```

El robot inicia pausado; selecciona la ventana de la ruta y pulsa Espacio para
iniciar o pausar. Las dos primeras marcas ejecutan la inspección con las poses
calibradas localmente. Las capturas se guardan en la Raspberry y se envían a la
computadora; cada vuelta usa un identificador común para asociar ambas celdas.

`physical_robot.launch.py` mantiene la operación física general con PS4 y no
se ejecuta al mismo tiempo que el seguimiento, pues comparten dispositivos.
La [guía física](src/assemblyscout_physical/README.md) explica la configuración
de cámaras, ESP32, poses, transferencia y calibración.

### Agente y chat físico en la computadora

El launch de escritorio arranca el receptor de fotos, el agente local y el chat
con el botón **Ver último reporte**. Por ejemplo, con la configuración actual:

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical physical_assistant.launch.py \
  capture_dir:=/home/zadrac/Documents/Codex/2026-09-05/con-base-en-lo-visto-en/capturas_robot \
  receiver_bind:=192.168.100.14
```

La carpeta y la IP se ajustan a cada instalación. El receptor utiliza el token
compartido configurado en ambos equipos; el archivo del token permanece local.
La transferencia usa HTTP con token y requiere una red confiable. Al llegar
cada imagen, el agente la analiza; el reporte conjunto aparece al reunir ambas
celdas y se actualiza al terminar Qwen. La computadora debe tener Ollama y
`qwen3-vl:2b-instruct`; la Raspberry no necesita Ollama.

La clasificación física todavía requiere validación: Qwen puede equivocarse y
las correcciones del operador pueden usarse como ejemplos para futuras consultas,
sin modificar los pesos del modelo. Quedan por completar el registro detallado
de eventos en el reporte, la evaluación con ejemplos de errores y el gemelo
digital físico en un launch separado.

## Organización

```text
src/
├── assemblyscout_autonomy/  # Visión, misión, reportes y chat local
├── assemblyscout_hardware/  # Puente y firmware del ESP32
├── assemblyscout_physical/  # Launch del robot físico y cámaras
├── assemblyscout_teleop/    # PS4 y telemetría de proximidad
└── robot_description/       # URDF, SDF, Gazebo, paneles y mallas
```

## Tecnologías

Ubuntu 24.04 · ROS 2 Jazzy · Gazebo Harmonic · RViz · Python · URDF · SDF ·
OpenCV · Ollama/Qwen3-VL · SolidWorks

## Autor

Ivan Vazquez Villar
