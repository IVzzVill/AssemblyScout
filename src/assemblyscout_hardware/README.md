# Base física y brazo

Este paquete prepara la conexión entre ROS 2 y el ESP32. El puente acepta el
mismo tópico `/assemblyscout/cmd_vel` que usa Gazebo. El firmware de la placa
está en `firmware/assemblyscout_esp32/assemblyscout_esp32.ino`.

## Base con ESP32

La Raspberry envía órdenes por USB a 115200 baudios. El ESP32 aplica un
watchdog de 500 ms: si deja de recibir una orden válida, ambos motores se
detienen. También devuelve los ticks de encoders, las distancias frontal y derecha, y la telemetría de la BMI270 en el mismo enlace serial.

El mapa usado en el firmware es el cableado documentado por el equipo:

| Función | GPIO ESP32 |
|---|---:|
| Encoder izquierdo A / B | 34 / 35 |
| Encoder derecho A / B | 32 / 33 |
| Cytron izquierda PWM / DIR | 27 / 14 |
| Cytron derecha PWM / DIR | 25 / 26 |
| I2C SDA / SCL | 21 / 22 |
| VL53L0X frontal y derecho: XSHUT | 18, 23 |
| XSHUT izquierdo, reservado y desactivado | 19 |

Antes de cargarlo hay que instalar en Arduino CLI el core `esp32:esp32` y la
bibliotecas `VL53L0X` de Pololu y `SparkFun BMI270 Arduino Library`. Antes del primer ensayo, revisar en el archivo
del firmware `WHEEL_TRACK_M`, `MAX_WHEEL_MPS` y los flags de sentido de motor.
El primer movimiento se prueba con las ruedas elevadas y velocidad limitada.

Para ejecutar el puente en la Raspberry cuando el ESP32 esté cargado y conectado:

```bash
ros2 launch assemblyscout_hardware physical_base.launch.py transport:=serial serial_port:=/dev/ttyUSB0
```

El puerto se confirma antes con `ls /dev/ttyUSB* /dev/ttyACM*`.

El puente publica `/physical/odom` a partir de los encoders. La primera
calibración usa la prueba de 40 cm: 5202.5 ticks/m a la izquierda y 4615.0
ticks/m a la derecha, con el encoder derecho invertido. Es una referencia
provisional: se ajustará cuando haya espacio para medir un metro completo.

Los sensores frontal y derecho están comprobados. El sensor izquierdo se
retiró del alcance físico y su XSHUT permanece en bajo para que no afecte el
bus I2C. La BMI270 comparte SDA/SCL en GPIO 21/22, publica aceleración y giro
y se combina con los encoders para estabilizar la odometría.

## Brazo con tres MG995

La propuesta de señales del ESP32 reserva pines actualmente libres en el mapa
del equipo. Debe verificarse en la shield antes de conectar los servos:

| Articulación | GPIO propuesto | Función |
|---|---:|---|
| Torreta | GPIO 16 | PWM de posición |
| Hombro | GPIO 17 | PWM de posición |
| Codo | GPIO 5 | PWM de posición |

Los tres cables de señal de los MG995 van a esos GPIO. El cable rojo de cada
servo va a una fuente exclusiva de 5 a 6 V y el cable negro o café va al GND de
esa fuente. El GND de esa fuente debe unirse una sola vez al GND del ESP32 para
compartir referencia de señal.

No alimentar los MG995 desde el pin 5 V de la Raspberry Pi, el ESP32 ni el
convertidor de 5 A actualmente destinado a la electrónica de la base. Para tres
servos se requiere una fuente o BEC independiente de 5 a 6 V, con margen real
para picos de corriente; como punto de partida, 10 A. Conviene colocar fusible,
interruptor de corte y un capacitor de al menos 1000 uF cerca de la distribución
del brazo.

Antes de montar el brazo completo:

1. Probar un solo servo sin carga, con una posición central segura.
2. Confirmar sentido y rango mecánico de cada articulación.
3. Medir los pulsos PWM que corresponden a reposo y a cada vista de inspección.
4. Conectar los tres servos y validar que la caída de tensión no reinicie ESP32
   ni Raspberry Pi.

Las posiciones del brazo en Gazebo se expresan en radianes. La relación entre
esos ángulos y los pulsos PWM físicos se calibra por articulación; no se debe
suponer que es idéntica para los tres MG995.

El firmware inicializa los servos físicos en las posiciones comprobadas de
arranque: torreta 90°, hombro 120° y codo 180°. El puente ROS escucha los
temas de la simulación y convierte radianes a grados físicos alrededor del
neutro configurado para cada articulación:

| Articulación | Tópico |
|---|---|
| Torreta | `/assemblyscout/arm/turret_position` |
| Hombro | `/assemblyscout/arm/shoulder_position` |
| Codo | `/assemblyscout/arm/elbow_position` |

Para ajustar la posición mecánica sin recompilar, inicia el sistema físico y
ejecuta en otra terminal:

```bash
source /opt/ros/jazzy/setup.bash
source ~/assemblyscout_ws/install/setup.bash
ros2 run assemblyscout_hardware arm_calibrator
```

Después usa `t <grados>`, `h <grados>` o `c <grados>`. El rango permitido es
10° a 180° para torreta y 20° a 180° para hombro y codo. Las poses de celda se
configuran en el paquete físico; HOME y la velocidad gradual están en firmware.
La telemetría informa órdenes solicitadas, no la posición real de los servos.
