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

## Integración física — avance del 4 de diciembre de 2026

**Seguimiento físico implementado; misión completa de inspección en integración.**
El seguimiento de cinta azul se probó en el robot. La búsqueda en abanico y la
fusión de IMU/encoders están implementadas y cubiertas por pruebas de software;
queda validar sus límites y calibración en el montaje real.

| Componente | Estado actual |
|---|---|
| ESP32 + Cytron | Motores controlados por serial; sentido corregido para el montaje |
| C920 | Seguimiento azul y detección de marcas rojas |
| Encoders + BMI270 | Giro combinado en el launch de seguimiento |
| Sensores frontal y derecho | Parada por proximidad o pérdida de telemetría válida |
| Brazo MG995 | HOME del firmware: torreta 90°, hombro 120°, codo 180° |
| Inspección automática | Primera celda probada; segunda celda y giro final pendientes de prueba física |
| Raspberry + computadora | Distribución prevista; despliegue completo pendiente |

### Qué conectar y encender

1. Conectar ESP32, C920 y Yuji por USB al equipo con ROS 2 Jazzy.
2. Encender la alimentación de motores para probar movimiento. Mantener GND común.
3. La alimentación regulada de servos es independiente. Al energizar/reiniciar,
   el brazo puede ir a HOME; dejar libre su recorrido.
4. Cerrar otros procesos que ocupen la cámara o el serial antes de lanzar seguimiento.
5. Al terminar, pausar, cerrar el launch y apagar la alimentación; sostener el brazo
   si puede caer al desenergizarlo.

El firmware ya cargado permanece en la ESP32. No se recompila ni se vuelve a
cargar para cada arranque de ROS. Este seguimiento no requiere Ollama ni Raspberry.

### Lanzamientos disponibles

- `line_follow.launch.py`: cámara y lógica de seguimiento; `drive:=true` agrega
  el puente ESP32, empieza pausado e integra IMU/encoders para la orientación.
- `physical_robot.launch.py`: componentes físicos generales, mando PS4,
  cámaras y EKF. No ejecuta todavía la misión autónoma completa y no debe
  abrirse junto al seguimiento porque compartirían cámara/serial.

### Pendientes para reproducir la misión de simulación

- Pose elegida para **ambas celdas**: torreta 10°, hombro 90°, codo 160°.
  Las dos celdas usan la secuencia automática; la segunda requiere prueba física.
  Para ajuste manual de celda 1 iniciar con `auto_inspection:=false`.
- La ventana Yuji muestra el tiempo desde que se ordenó la pose. La captura se
  intenta automáticamente 8 segundos después y guarda una foto en `~/Downloads`.
  Tras la captura se ordena HOME en secuencia: torreta, hombro y codo, con
  esperas estimadas de 13 segundos en total. El ciclo completo dura unos 21 s
  desde la orden de pose si todo funciona sin interrupciones. Luego continúa si hay imagen
  y sensores válidos. Si falla la captura, la base espera y Enter reintenta.
  No hay medición real de ángulos: los tiempos requieren validación física.
- Validar el ciclo de la segunda celda, los ángulos reales y el giro final.
- Adaptar y validar evasión física; hoy el seguimiento detiene ante obstáculos.
- Enviar capturas con reintentos desde
  Raspberry a la computadora para análisis y reportes.
- Preparar el launch de escritorio con agente, chat y botón de último reporte.
- Desplegar en Raspberry, configurar dispositivos y probar la misión completa.

La arquitectura prevista mantiene Ollama y reportes en la computadora; la
Raspberry ejecutará control y captura. El envío por SSH/SFTP aún no está integrado.
La [guía física](src/assemblyscout_physical/README.md) incluye instalación en
Raspberry, dispositivos, modo manual con PS4 y modo automático.

### Prueba física de seguimiento de cinta (C920)

El lanzamiento independiente `line_follow.launch.py` muestra la cámara real y la
interpretación de cinta azul/marcas rojas usando el detector de la simulación.
Cierra otros lanzamientos físicos y visores que ocupen la cámara o el puerto serial.

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical line_follow.launch.py
```

Por defecto es **solo visión**: no abre la ESP32 ni envía órdenes a los motores.
La ventana muestra imagen original, detecciones, estado, velocidad y giro propuestos.
Apunta la cámara hacia la cinta: debe aparecer en la franja inferior de la imagen.
Usa cinta azul sobre fondo contrastante, curvas suaves y marcas rojas transversales.
Los colores y la iluminación reales deben comprobarse en el visor antes de circular.

Para seguir la ruta con la base física, cierra el visor y ejecuta:

```bash
ros2 launch assemblyscout_physical line_follow.launch.py drive:=true
```

Este modo empieza **en pausa**. Con la ventana seleccionada, Espacio inicia/pausa,
R reinicia el recorrido (queda pausado en modo físico), Q o Escape cierran.
La velocidad nominal es 0.04 m/s, configurable con `speed:=0.04` (máximo 0.085).
El puente usa un tópico exclusivo para esta prueba y no arranca el control PS4.
No ejecutar simultáneamente `physical_robot.launch.py`.

- Sigue azul con corrección de giro limitada. Si pierde cinta cercana o imagen, se detiene.
- Al detectar la primera marca roja cercana, avanza hasta 3 segundos a velocidad
  reducida y realiza la inspección. Es un tiempo de prueba, no una distancia
  garantizada; se detiene antes si pierde la cinta demasiado tiempo o detecta
  un obstáculo. En la segunda marca se detiene al detectarla e inspecciona.
- Una marca persistente no cuenta dos veces; requiere desaparecer antes de rearmarse.
- En movimiento exige telemetría reciente y lecturas válidas de frente/derecha;
  se detiene si alguna es menor a 0.09 m.
- Las dos primeras paradas ordenan la pose, guardan una foto en Descargas y
  regresan a HOME. La tercera avanza hasta 3 s, se detiene y gira 90° en su eje, hacia la derecha
  por defecto; `final_turn_direction:=1` selecciona izquierda. El giro termina
  si falla la odometría, hay obstáculo o se excede el tiempo o desplazamiento.
  Las fotos son de prueba y aún no generan reportes. El firmware puede llevar
  los servos a su HOME al reiniciarse la ESP32.
- No detecta bordes de mesa: probar primero la visión sobre la mesa y el movimiento
  sobre el suelo, con espacio alrededor y acceso inmediato a la alimentación.

La cámara se selecciona por el identificador USB de la C920 (no la webcam integrada).
Puede sobrescribirse con `camera:=/dev/video2` y el serial con `serial_port:=/dev/ttyUSB0`.
Se publican `/physical/line/status` y `/physical/line/debug_image` para diagnóstico.

Para recompilar después de descargar estos cambios:

```bash
colcon build --packages-select assemblyscout_hardware assemblyscout_autonomy assemblyscout_physical --symlink-install
source install/setup.bash
```

#### Recuperación en abanico (montaje de cámara adelantada)

El seguimiento físico reduce la velocidad según la curva y suaviza el giro.
Tras al menos 0.3 s de cinta cercana válida, perderla con imagen aún disponible
activa una única búsqueda sin avance: aproximadamente 17° hacia un lado, 17°
hacia el otro respecto al rumbo original, y regreso al rumbo inicial. Máximo
8 s; se detiene si la odometría falta/envejece, hay obstáculo, supera 23° de
excursión o estima más de 3 cm de desplazamiento. No repite el abanico hasta
recuperar cinta válida durante 0.3 s. Espacio y Q siguen deteniendo la prueba.

Requiere `/physical/odom` reciente del puente ESP32; solo visión no genera
movimientos de búsqueda sin esa orientación. El lanzamiento combina 65% encoders y 35% giroscopio Z de la IMU
para estimar el giro en `/physical/odom`. Sin lectura IMU válida, usa encoders;
no integra el giroscopio a través de pausas de telemetría mayores a 0.5 s.
No supone una calibración métrica de perspectiva: aún hay que validar signo y escala de los
encoders y ajustar el seguimiento sobre la ruta real. La pérdida de cámara
siempre detiene, sin búsqueda. Estas modificaciones no afectan la simulación.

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
