# Robot físico

Esta sección es independiente de Gazebo. Hay dos lanzamientos: **manual con
PS4** y **autónomo con dos cámaras**. No deben ejecutarse a la vez: comparten
las cámaras y el puerto serial de la ESP32. La simulación tiene sus propios
paquetes y su launch está documentado en el README principal.

## Preparación en Raspberry Pi

El despliegue en Raspberry Pi aún debe validarse con el robot. Se requiere
Ubuntu 24.04, ROS 2 Jazzy, conexión de red y una sesión gráfica para las
ventanas del modo autónomo. En SSH sin escritorio ni pantalla no se verán.
La ESP32 mantiene su firmware al desconectarse: clonar el repositorio no lo
instala ni lo actualiza.

La primera vez, clona el repositorio **solo si la carpeta aún no existe**:

```bash
git clone https://github.com/IVzzVill/AssemblyScout.git ~/assemblyscout_ws
cd ~/assemblyscout_ws
```

Si ya existe el clon, revisa `git status` antes de `git pull`; conserva tus
cambios locales. Instala las herramientas de ROS/colcon y dependencias del
proyecto con `rosdep` (requiere red y contraseña de sudo):

```bash
source /opt/ros/jazzy/setup.bash
sudo apt update
sudo apt install -y python3-colcon-common-extensions python3-rosdep v4l-utils
rosdep update
rosdep install --from-paths src/assemblyscout_hardware src/assemblyscout_physical src/assemblyscout_autonomy src/assemblyscout_teleop --ignore-src -r -y
colcon build --packages-up-to assemblyscout_physical --symlink-install
source install/setup.bash
```

Si `rosdep update` indica que no está inicializado, ejecutar una sola vez
`sudo rosdep init` y repetir `rosdep update`. Si `rosdep install` muestra
dependencias sin resolver, resolverlas antes de compilar. Para el visor
opcional `rqt_image_view`, instalar `ros-jazzy-rqt-image-view`.

## Conexiones y dispositivos

Conectar C920, Yuji y ESP32 por USB. Encender las fuentes de motores y servos
según la prueba y mantener GND común. La ESP32 puede ordenar HOME al reiniciar:
dejar libre el recorrido. La C920 es para la línea y la Yuji para la pieza.

```bash
v4l2-ctl --list-devices
ls -l /dev/v4l/by-id/
ls -l /dev/serial/by-id/
```

Ambos launches usan por defecto los identificadores USB de las cámaras usadas
en desarrollo y `/dev/ttyUSB0` para la ESP32. Los identificadores pueden cambiar
en otra cámara o puerto: comprobarlos en la Raspberry. Si el puerto serial no se
abre por permisos, identificar su grupo con `ls -l /dev/ttyUSB0` y configurar el
acceso de la cuenta a ese grupo; volver a iniciar sesión después del cambio.

## Modo manual: PS4 y calibrador

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical physical_robot.launch.py
```

Inicia el puente ESP32, mando PS4, EKF, dos cámaras y servidor de video. El
robot recibe órdenes del mando: dejarlo en reposo al arrancar. Para cambiar
dispositivos se pueden pasar `serial_port:=/dev/ttyUSB0`,
`c920_device:=/dev/videoX` y `yuji_device:=/dev/videoY`, sustituyendo X e Y
por los dispositivos comprobados. Para omitir EKF usar `use_ekf:=false`.

En otra terminal, con el lanzamiento abierto, iniciar el calibrador:

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 run assemblyscout_hardware arm_calibrator
```

Escribir `t 90`, `h 120`, `c 180`, `estado` o `salir`. Los valores mostrados
son órdenes, no posiciones medidas. HOME: torreta 90°, hombro 120°, codo 180°.
El launch no abre automáticamente el calibrador. En la red local, el servidor
de video expone los temas de cámara en el puerto 8080:

```text
http://<IP_RASPBERRY>:8080/stream_viewer?topic=/assemblyscout/base/camera/image
http://<IP_RASPBERRY>:8080/stream_viewer?topic=/assemblyscout/arm/camera/image
```

## Modo autónomo: prueba física

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch assemblyscout_physical line_follow.launch.py drive:=true
```

Abre las ventanas C920 y Yuji, el puente y el control de ruta; arranca pausado.
Espacio inicia/pausa y Q cierra. Al finalizar el giro, Espacio inicia otra vuelta
si la base está detenida y los datos están disponibles; la marca anterior queda
bloqueada hasta desaparecer y avanzar 12 cm. Para cambiar cámaras o serial usar `camera:=/dev/videoX`,
`yuji_device:=/dev/videoY` y `serial_port:=/dev/ttyUSB0`.

El seguimiento está probado en la computadora. La primera marca ejecuta el
avance ajustado de 3 s; la segunda también avanza 3 s antes de detenerse,
ajustado para la pista física. Las dos celdas usan sus poses locales guardadas, guardan foto
local en `~/Downloads` y regresan a HOME. Tras la tercera marca avanza hasta
18 s (5 siguiendo la cinta y 13 manteniendo el rumbo alcanzado), se detiene y gira 90° a la derecha. Se ha realizado el recorrido completo con ambas inspecciones y el giro; los tiempos deben ajustarse a cada montaje. Si la captura falla, el robot queda detenido y Enter
reintenta. `auto_inspection:=false` deja las celdas en espera manual; sin
`drive:=true` solo se muestra la C920 y no se abre el puente.

El detector físico exige barra roja ancha y transversal junto a la cinta azul,
confirmada en dos de las últimas tres imágenes recientes; muestra `MARCAS n/3`. Para volver a contar después
de una marca debe desaparecer durante un segundo y la odometría indicar al
menos 12 cm desde ella. Los umbrales requieren calibración con la pista real.

La evasión física hace una exploración limitada hacia la derecha supervisada,
sin retroceso; si hay distancia suficiente, avanza hasta 12 cm, recupera la
orientación y espera ver la cinta antes de retomar. Si no hay espacio, falta
imagen, sensores u odometría, o no progresa, se detiene. Algunas interrupciones
se recuperan automáticamente cuando reaparecen datos válidos y espacio libre. Durante
el conteo de una marca o el giro final se detiene ante un obstáculo en vez de
evadir. El lado opuesto y la parte trasera no están cubiertos por sensores:
la maniobra requiere espacio libre y supervisión física. Hacer las primeras
pruebas sin obstáculos que puedan quedar fuera de la vista de los sensores.

El giro y las posiciones se estiman: no hay sensores de posición en los servos.
Hacer las primeras pruebas con espacio libre y vigilar el brazo.

La evasión se ha probado en la pista física; sus límites dependen de la escena y los sensores. La clasificación fiable
de piezas físicas requiere validación y referencias. Ollama no es necesario en la
Raspberry para los dos lanzamientos actuales.

## Transferencia de fotos a la computadora

El launch físico inicia un proceso independiente que busca fotos `inspeccion_celda*.png` en `~/Downloads` de la Raspberry y las envía al receptor de la computadora. Conserva los originales, registra los archivos enviados y reintenta los pendientes mientras el launch siga activo. Una caída de red no bloquea el control del robot. Las fotos existentes que aún no estén registradas también se envían.

La Raspberry lee `~/.config/assemblyscout/photo_transfer.json`, con `host`, `port` y `token`. El receptor debe estar abierto en la computadora antes de la inspección, por ejemplo:

```bash
python3 ~/assemblyscout_ws/src/assemblyscout_physical/assemblyscout_physical/photo_receiver.py --bind IP_COMPUTADORA --port 8765 --directory CARPETA_FOTOS --token-file ARCHIVO_TOKEN
```

Ambos equipos deben tener el mismo token secreto. La conexión es HTTP sin cifrado: usarla solo en una red local confiable. Tras reiniciar la computadora hay que volver a abrir el receptor; si cambia su IP, hay que actualizar `host` en la Raspberry y `--bind` en la computadora.

## Análisis preliminar de fotos reales

Con Ollama y `qwen3-vl:2b-instruct` disponibles en la computadora, iniciar en otra terminal:

```bash
python3 ~/assemblyscout_ws/src/assemblyscout_physical/assemblyscout_physical/physical_inspection_agent.py --directory CARPETA_FOTOS --watch
```

Al iniciar procesa las fotos nuevas y la foto anterior más reciente de cada celda. Compara cada una con un ejemplo de cada categoría en `~/Downloads/PIEZAS` (`CORRECTO CELDA 1`, `ERROR 1 CELDA 1`, etc.); puede cambiarse con `--catalog`. Estos ejemplos aportan contexto a cada consulta, no entrenan el modelo. La categoría es una sugerencia pendiente de revisión: no es un diagnóstico confirmado ni una criticidad validada.

Cada nueva vuelta incluye un identificador en los nombres de ambas fotos. Cuando llegan las dos, genera en `reportes_fisicos` un HTML y un JSON con el formato del reporte de simulación y el enlace `ultimo`. Si Qwen tarda o está desconectado, genera el reporte con el análisis pendiente y lo actualiza cuando el análisis termine. Nunca empareja automáticamente fotos antiguas que no tengan identificador de recorrido. Las imágenes y el catálogo permanecen locales y el chat de reportes de simulación no modifica estos reportes físicos.

### Inventario y evaluación del catálogo

Para registrar los ejemplos sin moverlos ni hacer una separación automática:

```bash
python3 ~/assemblyscout_ws/src/assemblyscout_physical/assemblyscout_physical/physical_dataset.py \
  --catalog ~/Downloads/PIEZAS --output ~/assemblyscout_dataset/inventario.json
```

El inventario conserva etiquetas, cámara, fecha EXIF, dimensiones y huellas SHA-256. Agrupa provisionalmente fotos cercanas en el tiempo; el operador debe confirmar qué fotos pertenecen a la misma sesión o pieza. Para evaluar se necesitan sesiones independientes, especialmente fotos tomadas con la Yuji en condiciones reales. No dividir al azar fotos casi idénticas de la misma sesión entre entrenamiento y prueba. La salida actual de Qwen es experimental y no autoriza aprobar ni rechazar un ensamble.
# Ajuste de posiciones del brazo en el robot

Las posiciones se guardan por celda en `~/.config/assemblyscout/inspection_poses.json` de la computadora que ejecuta el robot. Si falta el archivo se usa para ambas celdas torreta 10°, hombro 90° y codo 160°. Un archivo inválido impide iniciar la inspección automática. HOME es 90°, 120°, 180°.

Con la Raspberry y el robot preparados, iniciar el recorrido en modo de ajuste:

```bash
ros2 launch assemblyscout_physical line_follow.launch.py drive:=true calibration_mode:=true
```

En otra terminal con ROS y el workspace cargados, ejecutar `ros2 run assemblyscout_physical station_calibrator`. Al detenerse en cada celda, usar `t 10`, `h 90`, `c 160` (con los ángulos deseados), `estado` y `guardar`. La cámara Yuji permite observar la posición. El estado indica órdenes recibidas por el firmware, no la posición física medida. Tras guardar, ordenar `t 90`, `h 120`, `c 180`, esperar al menos 12 segundos y confirmar visualmente que terminó el movimiento; pulsar Espacio en la ventana de la ruta. Repetir en la segunda celda. En este modo no se toma foto automáticamente.

Para usar las posiciones guardadas, reiniciar con `ros2 launch assemblyscout_physical line_follow.launch.py drive:=true`. Los valores locales no se sincronizan con Git: deben copiarse si se cambia de computadora.

### Chat y reportes físicos en la computadora

La Raspberry ejecuta el launch físico; en la computadora del operador, con Ollama y
`qwen3-vl:2b-instruct` disponibles, ejecuta el siguiente launch. Inicia el receptor
HTTP, el agente de inspección y una ventana con chat y el botón **Ver último reporte**.
Mantén esta terminal abierta durante el recorrido. Cerrar el chat termina sus procesos.

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
colcon build --packages-select assemblyscout_physical --symlink-install
source install/setup.bash
ros2 launch assemblyscout_physical physical_assistant.launch.py \
  capture_dir:=/home/zadrac/Documents/Codex/2026-09-05/con-base-en-lo-visto-en/capturas_robot \
  receiver_bind:=192.168.100.14
```

Ajusta la carpeta y la IP a la computadora correspondiente. `capture_dir` contiene
el archivo `.receiver_token` ya compartido con la Raspberry; no lo subas al repositorio.
El puerto por defecto es 8765 y debe coincidir con la configuración de envío de la
Raspberry. Ejecuta una sola instancia del receptor y del agente: si ya están activos,
detén primero esas instancias para evitar conflictos. La transferencia HTTP utiliza
un token pero no cifra los datos, así que úsala solo en una red confiable.

El botón abre el reporte físico más reciente cuando existen las dos capturas del
mismo recorrido. La Raspberry debe tener la versión que incluye el identificador de
recorrido en las fotos; capturas antiguas sin ese identificador no se emparejan
automáticamente. El reporte puede aparecer con el análisis pendiente y actualizarse
cuando termine Qwen. Sus sugerencias son preliminares y requieren revisión humana;
no equivalen a un modelo entrenado ni certifican la pieza. El análisis en CPU puede
tardar varios minutos. Si Ollama no está disponible, aún se puede abrir el reporte.

Las correcciones guardadas en `capturas_robot/feedback/` se usan como ejemplos
para inspecciones posteriores; no modifican los pesos de Qwen ni sustituyen su
validación con capturas independientes. El registro detallado de eventos del
recorrido en el reporte está pendiente.
