# Navegación e inspección autónoma en simulación

La base sigue la cinta azul mediante la cámara fija del chasis. La cámara Yuji
montada en el brazo se usa exclusivamente para inspeccionar las piezas; no
interviene en el movimiento de la base.

`line_vision` analiza la zona de piso de `/assemblyscout/base/camera/image`,
segmenta azul saturado y publica desplazamiento, orientación y confianza.
Sombras, chasis y barras rojas se excluyen de la detección de ruta.

`mission_controller` usa esa señal para seguir rectas y curvas amplias. La base
avanza a `0.085 m/s` en rectas. Al detectar una barra roja de estación inicia
una cuenta: cinco segundos en la celda 1 y tres en la celda 2. Después se
detiene, posiciona el brazo, captura durante siete segundos y continúa el
circuito.

## Evasión de obstáculos

Los tres sensores consideran un obstáculo real solamente a `0.09 m` o menos;
lecturas laterales como `0.11 m` no interrumpen la marcha. Cuando una caja está
frente a la base y existe espacio lateral, el robot retrocede brevemente,
explora un giro corto por ambos lados y reintenta el desvío hasta recuperar un
frente libre. No completa vueltas enteras ni abandona la misión por un primer
intento fallido.

La base usa la cinta para orientarse después del desvío. Sólo vuelve a centrarse
sobre ella cuando frente, izquierda y derecha ya no detectan obstáculos.

## Inspección y reportes

`inspection_reporter` toma una foto de cada celda y clasifica de forma
determinista por el color de la pieza simulada:

- Verde: ensamble correcto, criticidad no crítica.
- Naranja: error 1, criticidad leve.
- Rojo oscuro: error 2, criticidad crítica.

Cada recorrido finalizado se guarda en `~/assemblyscout_ws/reports/` con:

- fecha de generación;
- capturas `celda_1.png` y `celda_2.png`;
- datos estructurados en `resultado.json`;
- reporte visual en `reporte.html`;
- una conclusión de Qwen cuando Ollama está disponible.

El acceso `~/assemblyscout_ws/reports/ultimo/` siempre apunta al reporte más
reciente.

`report_chat` abre junto con la simulación. Carga automáticamente todos los
reportes guardados y permite preguntar por hallazgos, criticidad, patrones y
comparaciones entre inspecciones sin seleccionar identificadores.

## Ejecución

```bash
cd ~/assemblyscout_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch robot_description gazebo.launch.py use_joystick:=false use_rviz:=false arrange_windows:=false use_autonomy:=true enable_arm:=true
```
