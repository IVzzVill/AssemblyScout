"""Puente ROS 2 para la base física controlada por ESP32.

En ``dry_run`` registra el protocolo que se enviará, permitiendo validar el
flujo PS4 -> safety_gate -> puente físico sin una Raspberry conectada.
"""

import json
import math
import time

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.node import Node
from sensor_msgs.msg import Imu, Range
from std_msgs.msg import Float64, String

from .protocol import arm_position_line, command_line, parse_state


class Esp32Bridge(Node):
    """Entrega órdenes de velocidad al ESP32 y publica telemetría física."""

    def __init__(self):
        super().__init__('esp32_bridge')
        self.declare_parameter('transport', 'dry_run')
        self.declare_parameter('serial_port', '/dev/ttyUSB0')
        self.declare_parameter('baudrate', 115200)
        self.declare_parameter('command_topic', '/assemblyscout/cmd_vel')
        self.declare_parameter('max_linear_mps', 0.15)
        self.declare_parameter('max_angular_radps', 0.70)
        self.declare_parameter('command_timeout_sec', 0.50)
        # Calibración inicial medida sobre 0.40 m. Se ajustará al medir 1 m.
        self.declare_parameter('left_ticks_per_meter', 5202.5)
        self.declare_parameter('right_ticks_per_meter', 4615.0)
        self.declare_parameter('left_encoder_sign', 1.0)
        self.declare_parameter('right_encoder_sign', -1.0)
        self.declare_parameter('wheel_track_m', 0.190)
        # El launch físico usa robot_localization como fuente oficial de la
        # fusión. Se conserva este modo opcional solo para usar el puente solo.
        self.declare_parameter('use_imu_heading', False)
        self.declare_parameter('imu_yaw_weight', 0.35)
        self.declare_parameter('odom_frame_id', 'odom')
        self.declare_parameter('base_frame_id', 'base_link')
        self.declare_parameter('enable_arm', True)
        self.declare_parameter('turret_neutral_deg', 90.0)
        self.declare_parameter('shoulder_neutral_deg', 120.0)
        self.declare_parameter('elbow_neutral_deg', 180.0)
        self.declare_parameter('turret_direction', 1.0)
        self.declare_parameter('shoulder_direction', 1.0)
        self.declare_parameter('elbow_direction', 1.0)

        self.transport_name = self.get_parameter('transport').value
        self.serial = None
        self.sequence = 0
        self.last_command = Twist()
        self.last_command_time = None
        self.last_wire_line = None
        self.serial_buffer = b''
        self.next_serial_retry = 0.0
        self.odom_x = 0.0
        self.odom_y = 0.0
        self.odom_heading = 0.0
        self.last_encoder_ticks = None
        self.last_odom_time = None

        self.status_publisher = self.create_publisher(
            String, '/physical/bridge/status', 10)
        self.state_publisher = self.create_publisher(
            String, '/physical/esp32_state', 10)
        self.odom_publisher = self.create_publisher(
            Odometry, '/physical/odom', 10)
        self.imu_publisher = self.create_publisher(
            Imu, '/imu/data', 10)
        self.range_publishers = {
            name: self.create_publisher(Range, f'/physical/range/{name}', 10)
            for name in ('front', 'left', 'right')
        }
        self.create_subscription(
            Twist,
            self.get_parameter('command_topic').value,
            self.command_callback,
            10,
        )
        for joint in ('turret', 'shoulder', 'elbow'):
            self.create_subscription(
                Float64,
                f'/assemblyscout/arm/{joint}_position',
                lambda message, name=joint: self.arm_position_callback(name, message),
                10,
            )
        self.create_timer(0.05, self.exchange)
        self.open_transport()

    def open_transport(self):
        """Abre serial solo en la Raspberry; dry_run no depende de hardware."""
        if self.transport_name == 'dry_run':
            self.publish_status('Modo local: se valida el protocolo sin ESP32.')
            return
        if self.transport_name != 'serial':
            raise ValueError('transport debe ser dry_run o serial')
        try:
            import serial  # pyserial se instala únicamente en la Raspberry.
            self.serial = serial.Serial(
                self.get_parameter('serial_port').value,
                self.get_parameter('baudrate').value,
                timeout=0.0,
            )
            self.publish_status('Puerto serial ESP32 conectado.')
        except Exception as error:  # Se reporta como estado ROS, no se mueve nada.
            self.publish_status(f'No se abrió el ESP32: {error}')
            self.get_logger().error(f'No se abrió el ESP32: {error}')

    def command_callback(self, message):
        self.last_command = message
        self.last_command_time = time.monotonic()

    def arm_position_callback(self, joint, message):
        """Convierte el ángulo ROS en radianes a un pulso seguro del MG995."""
        if not self.get_parameter('enable_arm').value:
            return
        radians = float(message.data)
        if not math.isfinite(radians):
            self.get_logger().warning('Ángulo de brazo no finito; se ignoró.')
            return
        neutral = self.get_parameter(f'{joint}_neutral_deg').value
        direction = self.get_parameter(f'{joint}_direction').value
        degrees = neutral + direction * math.degrees(radians)
        degrees = max(10.0 if joint == 'turret' else 20.0, min(180.0, degrees))
        self.sequence += 1
        line = arm_position_line(joint, degrees, self.sequence)
        self.last_wire_line = line
        if self.serial is not None:
            try:
                self.serial.write(line.encode('utf-8'))
            except Exception as error:
                self.serial_disconnected(error)
        elif self.transport_name == 'dry_run':
            self.get_logger().info(f'Brazo simulado recibe: {line.strip()}')

    def clamp_command(self):
        """Limita el primer movimiento físico a una velocidad conservadora."""
        result = Twist()
        now = time.monotonic()
        timeout = self.get_parameter('command_timeout_sec').value
        if self.last_command_time is None or now - self.last_command_time > timeout:
            return result
        linear_limit = self.get_parameter('max_linear_mps').value
        angular_limit = self.get_parameter('max_angular_radps').value
        result.linear.x = max(-linear_limit, min(linear_limit, self.last_command.linear.x))
        result.angular.z = max(-angular_limit, min(angular_limit, self.last_command.angular.z))
        return result

    def serial_disconnected(self, error):
        """Descarta órdenes antiguas y espera datos nuevos tras reconectar."""
        try:
            if self.serial is not None:
                self.serial.close()
        except Exception:
            pass
        self.serial = None
        self.serial_buffer = b''
        self.last_command = Twist()
        self.last_command_time = None
        self.last_encoder_ticks = None
        self.last_odom_time = None
        self.next_serial_retry = time.monotonic() + 2.0
        self.publish_status('Conexión ESP32 interrumpida; esperando reconexión.')
        self.get_logger().warning(f'Conexión ESP32 interrumpida: {error}')

    def exchange(self):
        if self.transport_name == 'serial' and self.serial is None:
            now = time.monotonic()
            if now < self.next_serial_retry:
                return
            self.next_serial_retry = now + 2.0
            self.open_transport()
            if self.serial is None:
                return
            # El primer comando tras reconectar es siempre detenerse.
            self.last_command = Twist()
            self.last_command_time = None
        command = self.clamp_command()
        self.sequence += 1
        wire_line = command_line(command.linear.x, command.angular.z, self.sequence)
        self.last_wire_line = wire_line
        if self.serial is not None:
            try:
                self.serial.write(wire_line.encode('utf-8'))
                self.read_serial()
            except Exception as error:
                self.serial_disconnected(error)
        elif self.transport_name == 'dry_run' and self.sequence % 20 == 0:
            self.get_logger().info(f'ESP32 simulado recibe: {wire_line.strip()}')

    def read_serial(self):
        """Acumula bytes hasta tener una línea JSON completa del ESP32.

        Un puerto serial no conserva los límites de las líneas: ``readline``
        no bloqueante podía entregar media telemetría y producir JSON inválido.
        """
        if self.serial is None or not self.serial.in_waiting:
            return
        self.serial_buffer += self.serial.read(self.serial.in_waiting)
        while b'\n' in self.serial_buffer:
            raw_bytes, self.serial_buffer = self.serial_buffer.split(b'\n', 1)
            raw = raw_bytes.decode('utf-8', errors='replace').strip()
            self.process_serial_records(raw)

    def process_serial_records(self, raw):
        """Extrae estados JSON aunque el USB incluya texto de arranque."""
        decoder = json.JSONDecoder()
        while raw:
            start = raw.find('{')
            if start < 0:
                return
            raw = raw[start:]
            try:
                message, consumed = decoder.raw_decode(raw)
            except json.JSONDecodeError as error:
                # Una trama USB aislada puede llegar dañada o contener texto
                # de arranque. Se descarta sin interrumpir la siguiente muestra.
                self.get_logger().debug(f'Telemetría ESP32 ignorada: {error}')
                return
            try:
                self.publish_state(parse_state(json.dumps(message)))
            except ValueError as error:
                self.get_logger().debug(f'Telemetría ESP32 ignorada: {error}')
            raw = raw[consumed:].lstrip()

    def publish_state(self, state):
        self.state_publisher.publish(String(data=json.dumps(state, sort_keys=True)))
        self.publish_odometry(state)
        self.publish_imu(state)
        for name in ('front', 'left', 'right'):
            if name + '_m' not in state:
                continue
            message = Range()
            message.header.stamp = self.get_clock().now().to_msg()
            message.header.frame_id = f'physical_{name}_range'
            message.radiation_type = Range.INFRARED
            message.field_of_view = 0.47
            message.min_range = 0.03
            message.max_range = 2.00
            message.range = state[name + '_m'] if state[name + '_m'] is not None else float('inf')
            self.range_publishers[name].publish(message)

    def publish_imu(self, state):
        """Convierte la telemetría cruda de la BMI270 a sensor_msgs/Imu.

        La BMI270 entrega aceleración en g y giro en grados/s. Aún no entrega
        orientación absoluta, por eso se marca esa covarianza como desconocida.
        """
        imu = state.get('imu')
        if not isinstance(imu, dict):
            return
        required = ('ax_g', 'ay_g', 'az_g', 'gx_dps', 'gy_dps', 'gz_dps')
        try:
            values = {key: float(imu[key]) for key in required}
        except (KeyError, TypeError, ValueError):
            self.get_logger().warning('Telemetría IMU incompleta; se ignoró la muestra.')
            return
        if not all(math.isfinite(value) for value in values.values()):
            self.get_logger().warning('Telemetría IMU no finita; se ignoró la muestra.')
            return
        message = Imu()
        message.header.stamp = self.get_clock().now().to_msg()
        message.header.frame_id = 'imu_link'
        message.orientation_covariance[0] = -1.0
        gravity = 9.80665
        message.linear_acceleration.x = values['ax_g'] * gravity
        message.linear_acceleration.y = values['ay_g'] * gravity
        message.linear_acceleration.z = values['az_g'] * gravity
        degrees_to_radians = math.pi / 180.0
        message.angular_velocity.x = values['gx_dps'] * degrees_to_radians
        message.angular_velocity.y = values['gy_dps'] * degrees_to_radians
        message.angular_velocity.z = values['gz_dps'] * degrees_to_radians
        self.imu_publisher.publish(message)

    def publish_odometry(self, state):
        """Integra distancia de encoders y corrige el giro con la BMI270."""
        if 'left_ticks' not in state or 'right_ticks' not in state:
            return
        ticks = (state['left_ticks'], state['right_ticks'])
        now = self.get_clock().now()
        if self.last_encoder_ticks is None:
            self.last_encoder_ticks = ticks
            self.last_odom_time = now
            return

        left_per_meter = self.get_parameter('left_ticks_per_meter').value
        right_per_meter = self.get_parameter('right_ticks_per_meter').value
        wheel_track = self.get_parameter('wheel_track_m').value
        if left_per_meter <= 0.0 or right_per_meter <= 0.0 or wheel_track <= 0.0:
            self.get_logger().error('La calibración de odometría debe ser positiva.')
            return
        delta_left = ((ticks[0] - self.last_encoder_ticks[0]) /
                      left_per_meter * self.get_parameter('left_encoder_sign').value)
        delta_right = ((ticks[1] - self.last_encoder_ticks[1]) /
                       right_per_meter * self.get_parameter('right_encoder_sign').value)
        delta_distance = (delta_left + delta_right) / 2.0
        encoder_delta_heading = (delta_right - delta_left) / wheel_track
        elapsed = None
        if self.last_odom_time is not None:
            elapsed = (now - self.last_odom_time).nanoseconds / 1e9
        delta_heading = encoder_delta_heading
        imu_yaw_rate = self.imu_yaw_rate(state)
        if (self.get_parameter('use_imu_heading').value and elapsed and 0.0 < elapsed <= 0.5
                and imu_yaw_rate is not None):
            weight = self.get_parameter('imu_yaw_weight').value
            weight = max(0.0, min(1.0, weight))
            # Mezcla incremental de encoders y giroscopio. No elimina la deriva;
            # requiere verificar eje Z, sesgo y signos en el montaje físico.
            delta_heading = ((1.0 - weight) * encoder_delta_heading +
                             weight * imu_yaw_rate * elapsed)
        midpoint_heading = self.odom_heading + delta_heading / 2.0
        self.odom_x += delta_distance * math.cos(midpoint_heading)
        self.odom_y += delta_distance * math.sin(midpoint_heading)
        self.odom_heading = math.atan2(
            math.sin(self.odom_heading + delta_heading),
            math.cos(self.odom_heading + delta_heading),
        )

        message = Odometry()
        message.header.stamp = now.to_msg()
        message.header.frame_id = self.get_parameter('odom_frame_id').value
        message.child_frame_id = self.get_parameter('base_frame_id').value
        message.pose.pose.position.x = self.odom_x
        message.pose.pose.position.y = self.odom_y
        message.pose.pose.orientation.z = math.sin(self.odom_heading / 2.0)
        message.pose.pose.orientation.w = math.cos(self.odom_heading / 2.0)
        # Incertidumbre inicial conservadora: el EKF combina esta estimación
        # de encoders con el giroscopio de la BMI270.
        message.pose.covariance[0] = 0.02
        message.pose.covariance[7] = 0.02
        message.pose.covariance[35] = 0.08
        if elapsed and elapsed > 0.0:
            message.twist.twist.linear.x = delta_distance / elapsed
            message.twist.twist.angular.z = delta_heading / elapsed
            message.twist.covariance[0] = 0.04
            message.twist.covariance[35] = 0.12
        self.odom_publisher.publish(message)
        self.last_encoder_ticks = ticks
        self.last_odom_time = now

    @staticmethod
    def imu_yaw_rate(state):
        """Extrae la velocidad de giro vertical de la BMI270 en rad/s."""
        imu = state.get('imu')
        if not isinstance(imu, dict):
            return None
        try:
            value = float(imu['gz_dps'])
        except (KeyError, TypeError, ValueError):
            return None
        if not math.isfinite(value):
            return None
        return value * math.pi / 180.0

    def publish_status(self, text):
        self.status_publisher.publish(String(data=text))

    def destroy_node(self):
        if self.serial is not None:
            self.serial.close()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = Esp32Bridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
