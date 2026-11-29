# Navegación autónoma en simulación

Este paquete sigue la cinta azul del circuito mediante la cámara fija del
chasis. La cámara Yuji del brazo se reserva para inspección y no interviene en
el movimiento de la base. Con `enable_arm:=false`, valor usado durante la
validación de ruta, el brazo no recibe órdenes.

`line_vision` toma `/assemblyscout/base/camera/image`, analiza sólo la zona de
piso y segmenta azul saturado. Mide el centro de la cinta en tres franjas:
cerca, media y lejana. Publica el desplazamiento lateral, la orientación de la
ruta y una confianza. La imagen `/assemblyscout/vision/debug_image` permite
ver la región analizada, la cinta aceptada y los puntos usados por el
controlador. Sombras, chasis y las barras rojas no se interpretan como ruta.

`mission_controller` usa la franja más cercana para corregir el giro. Reduce
velocidad al ver una curva, avanza a 0.065 m/s en rectas y hace una búsqueda
limitada si pierde la cinta. La ruta de Gazebo mantiene rectas en los tramos
rectos y arcos amplios en los cambios de dirección.

## Estado actual

La base completa el circuito de cinta azul en simulación. Las marcas rojas de
las estaciones son visibles, pero por ahora se ignoran para validar solamente
la navegación.

## Pendiente

- Detectar la marca roja y detener la base en cada estación.
- Mover el brazo únicamente después de detenerse para hacer la inspección.
- Capturar y evaluar la imagen de cada pieza.

## Ejecución

```bash
ros2 launch robot_description gazebo.launch.py use_joystick:=false use_rviz:=false arrange_windows:=false use_autonomy:=true enable_arm:=false
```
