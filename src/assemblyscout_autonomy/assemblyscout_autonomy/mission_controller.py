"""Controlador de ruta simulada: inicio, estaciones de inspección y regreso."""

import json
import time
from math import atan2, hypot, isfinite

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.node import Node
from sensor_msgs.msg import LaserScan
from std_msgs.msg import Float64, String

from .route import MISSION_ROUTE, wrap_angle


def escape_turn_direction(front, left, right, fallback=1.0):
    """Elige el giro que aumenta antes el espacio libre alrededor de la base."""
    if left is not None and right is not None:
        if left == right:
            return fallback
        return 1.0 if left > right else -1.0
    if left is not None:
        return -1.0
    if right is not None:
        return 1.0
    return fallback


class MissionController(Node):
    """Sigue los puntos de la ruta y mantiene la base detenida al inspeccionar."""

    ARM_POSES = {
        'reposo': (0.0, 0.0, 0.0),
        # Posturas medidas por el operador desde el panel de Gazebo para que
        # la Yuji mire cada celda de inspección.
        'estacion_1': (-1.20, -0.76, 0.30),
        'estacion_2': (-1.51, -0.36, -0.09),
    }

    def __init__(self):
        super().__init__('mission_controller')
        self.declare_parameter('cmd_vel_topic', '/assemblyscout/cmd_vel_raw')
        self.declare_parameter('odom_topic', '/odom')
        self.declare_parameter('max_linear_mps', 0.12)
        self.declare_parameter('max_angular_radps', 0.55)
        self.declare_parameter('position_tolerance_m', 0.045)
        self.declare_parameter('yaw_tolerance_rad', 0.10)
        self.declare_parameter('inspection_hold_sec', 4.0)
        self.declare_parameter('calibration_station_1', False)
        self.declare_parameter('enable_arm', False)
        self.declare_parameter('follow_black_line_until_station_1', True)
        self.declare_parameter('line_follow_only', True)
        self.declare_parameter('line_follow_gain', 1.55)
        self.declare_parameter('line_follow_heading_gain', 0.85)
        self.declare_parameter('line_follow_derivative_gain', 0.10)
        self.declare_parameter('line_follow_speed_mps', 0.085)
        self.declare_parameter('line_follow_max_angular_radps', 0.75)
        self.declare_parameter('line_follow_deadband', 0.035)
        self.declare_parameter('line_lost_stop_sec', 0.70)
        self.declare_parameter('line_search_sec', 9.0)
        self.declare_parameter('line_search_angular_radps', 0.35)
        self.declare_parameter('line_search_switch_sec', 3.0)
        self.declare_parameter('blue_marker_stop_distance_m', 0.22)
        self.declare_parameter('line_station_min_progress_m', 0.25)
        self.declare_parameter('red_station_delay_sec', 5.0)
        self.declare_parameter('red_station_2_delay_sec', 3.0)
        self.declare_parameter('station_inspection_sec', 7.0)
        # Obstáculos reales: 9 cm o menos. Lecturas laterales de 0.10-0.11 m
        # no bloquean la trayectoria del chasis.
        self.declare_parameter('obstacle_stop_distance_m', 0.09)
        self.declare_parameter('obstacle_clear_distance_m', 0.115)
        self.declare_parameter('obstacle_escape_angular_radps', 0.55)
        self.declare_parameter('front_block_timeout_sec', 8.0)
        self.declare_parameter('obstacle_retreat_speed_mps', 0.045)
        self.declare_parameter('obstacle_retreat_sec', 0.80)
        self.declare_parameter('obstacle_max_turn_rad', 0.78)
        self.declare_parameter('obstacle_probe_speed_mps', 0.045)
        self.declare_parameter('obstacle_probe_sec', 0.70)

        self.command_publisher = self.create_publisher(
            Twist, self.get_parameter('cmd_vel_topic').value, 10)
        self.status_publisher = self.create_publisher(
            String, '/assemblyscout/mission/status', 10)
        self.arm_publishers = {
            'turret': self.create_publisher(
                Float64, '/assemblyscout/arm/turret_position', 10),
            'shoulder': self.create_publisher(
                Float64, '/assemblyscout/arm/shoulder_position', 10),
            'elbow': self.create_publisher(
                Float64, '/assemblyscout/arm/elbow_position', 10),
        }
        self.create_subscription(
            Odometry, self.get_parameter('odom_topic').value,
            self.odom_callback, 10)
        self.create_subscription(
            String, '/assemblyscout/vision/line', self.vision_callback, 10)
        self.ranges = {'front': None, 'left': None, 'right': None}
        self.line_offset = None
        self.line_heading = 0.0
        self.line_confidence = 0.0
        self.line_closest_band = None
        self.filtered_line_offset = None
        self.filtered_line_heading = 0.0
        self.line_offset_derivative = 0.0
        self.last_line_sample_time = None
        self.last_line_direction = 1.0
        self.line_route_progress_m = 0.0
        self.line_search_started = None
        self.black_route_visible = False
        self.blue_station_marker = False
        self.red_station_marker = False
        # Pulso persistente entre dos ciclos de control: la cámara puede pasar
        # de rojo a azul antes del siguiente temporizador, pero una barra que
        # ya cruzó la franja cercana debe iniciar el conteo una sola vez.
        self.red_station_event = False
        self.station_stop_due = None
        self.station_inspection_due = None
        self.completed_station_count = 0
        self.active_inspection_station = None
        self.vision_time = None
        self.line_seen_time = None
        self.range_times = {'front': None, 'left': None, 'right': None}
        for name in self.ranges:
            self.create_subscription(
                LaserScan, f'/assemblyscout/range/{name}/scan',
                lambda message, sensor=name: self.scan_callback(sensor, message), 10)
        self.create_timer(0.05, self.control_step)

        self.x = None
        self.y = None
        self.yaw = None
        self.waypoint_index = 0
        self.first_station_index = next(
            index for index, point in enumerate(MISSION_ROUTE)
            if point.inspection_station == 1)
        self.phase = 'esperando_odom'
        self.inspection_until_ns = None
        self.arm_settle_until_ns = None
        self.avoid_target_yaw = None
        self.obstacle_started = None
        self.obstacle_turn_direction = 1.0
        self.obstacle_reference_yaw = None
        self.obstacle_target_yaw = None
        self.obstacle_checked_opposite_side = False
        self.obstacle_probe_until = None
        self.obstacle_retreat_until = None
        self.obstacle_probe_used = False
        self.obstacle_alert = None
        self.last_status = None
        self.publish_arm_pose('reposo')

    def odom_callback(self, message):
        pose = message.pose.pose
        self.x = pose.position.x
        self.y = pose.position.y
        # Yaw de un cuaternión plano.
        q = pose.orientation
        self.yaw = atan2(2.0 * (q.w * q.z + q.x * q.y),
                         1.0 - 2.0 * (q.y * q.y + q.z * q.z))

    def publish_arm_pose(self, pose_name):
        # El brazo no participa en la navegación. Sólo se habilita cuando el
        # operador decida configurar explícitamente una inspección.
        if not self.get_parameter('enable_arm').value:
            return
        for joint, value in zip(('turret', 'shoulder', 'elbow'),
                                self.ARM_POSES[pose_name]):
            self.arm_publishers[joint].publish(Float64(data=value))

    def vision_callback(self, message):
        """Recibe la cinta negra y barra azul vistas por la cámara del chasis."""
        try:
            reading = json.loads(message.data)
            self.black_route_visible = bool(reading.get('ruta_negra'))
            self.blue_station_marker = bool(reading.get('marca_estacion_azul'))
            previous_red_marker = self.red_station_marker
            self.red_station_marker = bool(reading.get('marca_estacion_roja'))
            if self.red_station_marker and not previous_red_marker:
                self.red_station_event = True
            self.line_confidence = float(reading.get('confianza_ruta', 0.0))
            band = reading.get('franja_cercana')
            self.line_closest_band = int(band) if band is not None else None
            offset = reading.get('desviacion')
            heading = reading.get('angulo_linea')
            self.line_offset = float(offset) if offset is not None else None
            self.line_heading = float(heading) if heading is not None else 0.0
            now = time.monotonic()
            if (self.line_offset is not None and self.black_route_visible and
                    self.line_confidence >= 0.55):
                previous = self.filtered_line_offset
                previous_time = self.last_line_sample_time
                # La franja inferior es la referencia que toca el chasis. Un
                # filtro demasiado lento hacía que, en una curva, persiguiera
                # una posición que ya había quedado atrás.
                self.filtered_line_offset = (self.line_offset if previous is None
                                             else 0.45 * previous + 0.55 * self.line_offset)
                self.filtered_line_heading = (0.70 * self.filtered_line_heading +
                                              0.30 * self.line_heading)
                if previous is not None and previous_time is not None:
                    elapsed = max(now - previous_time, 0.02)
                    raw_derivative = (self.filtered_line_offset - previous) / elapsed
                    self.line_offset_derivative = (0.70 * self.line_offset_derivative +
                                                   0.30 * raw_derivative)
                self.last_line_sample_time = now
                # Para una curva, la pendiente de la cinta adelanta mejor el
                # lado de giro que el centro instantáneo, que suele estar casi
                # en cero justo antes de perderla.
                preferred_turn = (self.filtered_line_heading
                                  if abs(self.filtered_line_heading) >= 0.08
                                  else self.filtered_line_offset)
                self.last_line_direction = (1.0 if preferred_turn >= 0.0 else -1.0)
                self.line_seen_time = now
            self.vision_time = now
        except (TypeError, ValueError, json.JSONDecodeError):
            return

    def fresh_line_observation(self):
        """Entrega medición reciente; no inventa avance cuando la línea se pierde."""
        if self.filtered_line_offset is None or self.line_seen_time is None:
            return None
        age = time.monotonic() - self.line_seen_time
        if age > self.get_parameter('line_lost_stop_sec').value:
            return None
        return (self.filtered_line_offset, self.filtered_line_heading,
                self.line_offset_derivative, self.line_confidence,
                self.line_closest_band)

    def following_first_black_line(self):
        """La cámara guía el tramo desde Inicio hasta la primera barra azul."""
        return (self.get_parameter('follow_black_line_until_station_1').value and
                self.waypoint_index <= self.first_station_index)

    def follow_black_line(self, distance):
        """Sigue la ruta por tramos: recto, buscar esquina, recto otra vez.

        La cámara centra el chasis mientras hay cinta. Al terminar un tramo no
        inventa una curva: gira sobre la esquina hasta redetectar el siguiente
        segmento negro y entonces vuelve a avanzar recto.
        """
        observation = self.fresh_line_observation()
        if observation is None:
            if self.line_seen_time is None:
                return False
            lost_for = time.monotonic() - self.line_seen_time
            if lost_for > self.get_parameter('line_search_sec').value:
                return False
            if self.line_search_started is None:
                self.line_search_started = time.monotonic()
            elapsed = time.monotonic() - self.line_search_started
            # Explora primero hacia el último lado donde se veía la cinta; si
            # no la encuentra, alterna para no quedarse atrapado en una vuelta.
            interval = self.get_parameter('line_search_switch_sec').value
            sweep = int(elapsed / interval)
            direction = self.last_line_direction if sweep % 2 == 0 else -self.last_line_direction
            command = Twist()
            command.angular.z = (-direction *
                                 self.get_parameter('line_search_angular_radps').value)
            self.command_publisher.publish(command)
            self.phase = 'buscando_siguiente_tramo'
            return True

        self.line_search_started = None
        offset, heading, derivative, confidence, closest_band = observation
        command = Twist()
        base_speed = min(
            self.get_parameter('line_follow_speed_mps').value,
            self.get_parameter('max_linear_mps').value,
            0.55 * distance,
        )
        deadband = self.get_parameter('line_follow_deadband').value
        # Mientras haya obstáculo, avoid_obstacle tiene prioridad y no se
        # llega a esta función. Aquí todos los sensores ya están libres, por
        # lo que la base puede volver a centrar la cinta con normalidad.
        lateral = 0.0 if abs(offset) <= deadband else offset
        recovery_scale = 1.0
        # Sobre un tramo, casi todo el movimiento es recto. Sólo corrige lo
        # necesario para devolver el centro de la cinta al centro de imagen.
        # Si sólo aparece cinta lejana, primero se orienta hacia ella. Así no
        # cruza la esquina antes de que el tramo llegue al centro de la cámara.
        approach_scale = 1.0 if closest_band == 0 else 0.38
        # Reducir avance antes de la curva deja que el centro cercano siga el
        # arco de la cinta; no alcanza directamente el tramo que aparece más
        # lejos en la imagen.
        curve_scale = max(0.38, 1.0 - 0.60 * min(1.0, abs(heading)))
        command.linear.x = (base_speed * max(0.55, confidence) *
                            approach_scale * curve_scale * recovery_scale)
        # El giro se decide con la cinta de la franja más cercana al chasis.
        # El ángulo de las franjas lejanas sirve para bajar velocidad, pero no
        # se suma al giro: en un arco puede apuntar al lado contrario y
        # cancelar justo la corrección que mantiene la rueda sobre la cinta.
        turn = -(self.get_parameter('line_follow_gain').value * lateral +
                 0.06 * self.get_parameter('line_follow_derivative_gain').value * derivative)
        limit = self.get_parameter('line_follow_max_angular_radps').value
        command.angular.z = max(-limit, min(limit, turn))
        self.command_publisher.publish(command)
        self.line_route_progress_m += command.linear.x * 0.05
        self.phase = 'siguiendo_tramo_recto'
        return True

    def scan_callback(self, sensor, message):
        valid = [value for value in message.ranges if isfinite(value)]
        self.ranges[sensor] = min(valid) if valid else float('inf')
        self.range_times[sensor] = time.monotonic()

    def fresh_range(self, sensor):
        stamp = self.range_times[sensor]
        if stamp is None or time.monotonic() - stamp > 0.5:
            return None
        return self.ranges[sensor]

    def publish_stop(self):
        self.command_publisher.publish(Twist())

    def obstacle_distances(self):
        return {name: self.fresh_range(name) for name in self.ranges}

    def obstacle_present(self, distances):
        threshold = self.get_parameter('obstacle_stop_distance_m').value
        return any(distance is not None and distance <= threshold
                   for distance in distances.values())

    def obstacle_clear(self, distances):
        # La reincorporación al centro sólo ocurre cuando ningún sensor
        # considera ya un obstáculo con el umbral operativo de 9 cm.
        return not self.obstacle_present(distances)

    def avoid_obstacle(self):
        """Escanea dos ángulos acotados; nunca completa una vuelta entera."""
        distances = self.obstacle_distances()
        now = time.monotonic()
        if self.obstacle_started is None:
            self.obstacle_started = now
            self.obstacle_reference_yaw = self.yaw
            self.obstacle_turn_direction = escape_turn_direction(
                distances['front'], distances['left'], distances['right'],
                self.last_line_direction)
            max_turn = self.get_parameter('obstacle_max_turn_rad').value
            self.obstacle_target_yaw = wrap_angle(
                self.obstacle_reference_yaw + self.obstacle_turn_direction * max_turn)
            self.obstacle_checked_opposite_side = False
            self.obstacle_probe_until = None
            self.obstacle_probe_used = False
            lateral_clear = any(
                distance is None or distance >= self.get_parameter(
                    'obstacle_clear_distance_m').value
                for distance in (distances['left'], distances['right']))
            front_blocked = (distances['front'] is not None and
                             distances['front'] <= self.get_parameter(
                                 'obstacle_stop_distance_m').value)
            # Si hay costado libre, primero retrocede 3-4 cm. Eso libera el
            # borde de la caja y permite que el giro corto no se quede mirando
            # permanentemente al obstáculo.
            self.obstacle_retreat_until = (
                now + self.get_parameter('obstacle_retreat_sec').value
                if front_blocked and lateral_clear else None)
            self.obstacle_alert = 'Evitando obstáculo: buscando ruta libre.'

        if self.obstacle_retreat_until is not None:
            if now < self.obstacle_retreat_until:
                command = Twist()
                command.linear.x = -self.get_parameter('obstacle_retreat_speed_mps').value
                self.command_publisher.publish(command)
                self.phase = 'liberando_espacio'
                return True
            self.obstacle_retreat_until = None

        # Sólo se libera tras recuperar espacio y una cinta válida. Así no
        # vuelve a avanzar simplemente porque el sensor dejó de mirar la caja.
        if self.obstacle_clear(distances) and self.fresh_line_observation() is not None:
            self.obstacle_started = None
            self.obstacle_reference_yaw = None
            self.obstacle_target_yaw = None
            self.obstacle_probe_until = None
            self.obstacle_retreat_until = None
            self.obstacle_alert = None
            self.phase = 'recuperando_ruta'
            return False

        front_is_clear = (distances['front'] is None or
                          distances['front'] >= self.get_parameter(
                              'obstacle_clear_distance_m').value)
        if self.obstacle_probe_until is not None:
            if now < self.obstacle_probe_until and front_is_clear:
                command = Twist()
                command.linear.x = self.get_parameter('obstacle_probe_speed_mps').value
                self.command_publisher.publish(command)
                self.phase = 'probando_paso_libre'
                return True
            self.obstacle_probe_until = None

        yaw_error = wrap_angle(self.obstacle_target_yaw - self.yaw)
        if abs(yaw_error) <= self.get_parameter('yaw_tolerance_rad').value:
            # Tras el primer ángulo se permite un avance de prueba de 3 cm.
            # Si no reaparece cinta, se revisa sólo el ángulo opuesto.
            if front_is_clear and not self.obstacle_probe_used:
                self.obstacle_probe_used = True
                self.obstacle_probe_until = now + self.get_parameter('obstacle_probe_sec').value
                return True
            if not self.obstacle_checked_opposite_side:
                self.obstacle_checked_opposite_side = True
                max_turn = self.get_parameter('obstacle_max_turn_rad').value
                self.obstacle_target_yaw = wrap_angle(
                    self.obstacle_reference_yaw - self.obstacle_turn_direction * max_turn)
            else:
                # No se abandona la misión si hay laterales libres. Se inicia
                # otro desvío corto desde la postura alcanzada, alternando el
                # primer lado de búsqueda. Cada ciclo añade una pequeña
                # retirada y evita tanto vueltas completas como rendirse.
                self.obstacle_started = now
                self.obstacle_reference_yaw = self.yaw
                self.obstacle_turn_direction *= -1.0
                max_turn = self.get_parameter('obstacle_max_turn_rad').value
                self.obstacle_target_yaw = wrap_angle(
                    self.obstacle_reference_yaw + self.obstacle_turn_direction * max_turn)
                self.obstacle_checked_opposite_side = False
                self.obstacle_probe_used = False
                lateral_clear = any(
                    distance is None or distance >= self.get_parameter(
                        'obstacle_clear_distance_m').value
                    for distance in (distances['left'], distances['right']))
                front_blocked = (distances['front'] is not None and
                                 distances['front'] <= self.get_parameter(
                                     'obstacle_stop_distance_m').value)
                self.obstacle_retreat_until = (
                    now + self.get_parameter('obstacle_retreat_sec').value
                    if front_blocked and lateral_clear else None)
                self.obstacle_alert = 'Obstáculo persistente: reintentando desvío.'
                return True

        command = Twist()
        angular = self.get_parameter('obstacle_escape_angular_radps').value
        command.angular.z = angular if yaw_error >= 0.0 else -angular
        self.command_publisher.publish(command)
        self.phase = 'evitando_obstaculo'
        return True

    def publish_status(self, waypoint=None):
        pending_seconds = None
        if self.station_stop_due is not None:
            pending_seconds = max(0.0, self.station_stop_due - time.monotonic())
        payload = {
            'phase': self.phase,
            'waypoint_index': self.waypoint_index,
            'waypoint': waypoint.name if waypoint else None,
            'inspection_station': (
                waypoint.inspection_station if waypoint else self.active_inspection_station),
            'detencion_en_sec': round(pending_seconds, 1) if pending_seconds is not None else None,
            'alerta_obstaculo': self.obstacle_alert,
        }
        serialized = json.dumps(payload, sort_keys=True)
        if serialized != self.last_status:
            self.status_publisher.publish(String(data=serialized))
            self.last_status = serialized
            self.get_logger().info(f'Misión: {serialized}')

    def start_station_action(self, waypoint):
        """Detiene la base; en calibración deja el brazo libre en estación 1."""
        self.publish_stop()
        if (waypoint.inspection_station == 1 and
                self.get_parameter('calibration_station_1').value):
            self.phase = 'calibrando_estacion_1'
            self.publish_status(waypoint)
            return
        self.start_inspection_capture(waypoint)

    def start_inspection_capture(self, waypoint):
        self.publish_stop()
        self.phase = 'inspeccion'
        self.publish_arm_pose(f'estacion_{waypoint.inspection_station}')
        duration_ns = int(self.get_parameter('inspection_hold_sec').value * 1e9)
        self.inspection_until_ns = self.get_clock().now().nanoseconds + duration_ns

    def return_to_route(self, waypoint):
        self.publish_stop()
        self.publish_arm_pose('reposo')
        # Mantiene reposo antes de que vuelva a arrancar la base.
        self.arm_settle_until_ns = self.get_clock().now().nanoseconds + int(1.0e9)
        self.phase = 'regreso_ruta'
        if self.waypoint_index + 1 < len(MISSION_ROUTE):
            next_waypoint = MISSION_ROUTE[self.waypoint_index + 1]
            self.avoid_target_yaw = atan2(next_waypoint.y - waypoint.y,
                                         next_waypoint.x - waypoint.x)
        else:
            self.avoid_target_yaw = waypoint.yaw

    def start_next_leg(self):
        self.waypoint_index += 1
        self.phase = 'ruta'
        self.inspection_until_ns = None
        self.avoid_target_yaw = None

    def turn_to_target(self, waypoint):
        yaw_error = wrap_angle(self.avoid_target_yaw - self.yaw)
        if abs(yaw_error) <= self.get_parameter('yaw_tolerance_rad').value:
            return True
        command = Twist()
        limit = self.get_parameter('max_angular_radps').value
        command.angular.z = max(-limit, min(limit, 2.0 * yaw_error))
        self.command_publisher.publish(command)
        self.publish_status(waypoint)
        return False

    def control_step(self):
        if self.x is None:
            self.publish_stop()
            self.publish_status()
            return

        # Durante una inspección o la cuenta de estación la base mantiene su
        # comportamiento programado. En los demás tramos la evasión tiene
        # prioridad sobre el seguimiento de cinta.
        protected_phases = {'inspeccion_estacion', 'inspeccion',
                            'calibrando_estacion_1', 'regreso_ruta'}
        if self.phase not in protected_phases:
            distances = self.obstacle_distances()
            if self.obstacle_started is not None or self.obstacle_present(distances):
                self.avoid_obstacle()
                self.publish_status()
                return

        if self.phase == 'inspeccion_estacion':
            self.publish_stop()
            self.publish_arm_pose(f'estacion_{self.active_inspection_station}')
            if time.monotonic() >= self.station_inspection_due:
                self.completed_station_count = max(
                    self.completed_station_count, self.active_inspection_station or 0)
                self.station_inspection_due = None
                self.phase = 'ruta'
                self.get_logger().info(
                    f'Inspección de celda {self.active_inspection_station} completada; '
                    'se reanuda la ruta.')
                self.publish_status()
                return
            self.publish_status()
            return

        if self.station_stop_due is not None:
            if time.monotonic() >= self.station_stop_due:
                self.station_stop_due = None
                inspection_time = self.get_parameter('station_inspection_sec').value
                self.station_inspection_due = time.monotonic() + inspection_time
                self.phase = 'inspeccion_estacion'
                self.publish_stop()
                self.publish_arm_pose(f'estacion_{self.active_inspection_station}')
                self.get_logger().info(
                    f'Brazo en postura de inspección para celda '
                    f'{self.active_inspection_station}; captura durante '
                    f'{inspection_time:.1f} segundos.')
                self.publish_status()
                return
            # Durante el conteo la base sigue la misma cinta azul. No se
            # detiene al ver rojo: se detiene cinco segundos después.
            if self.follow_black_line(1.0):
                self.phase = 'conteo_estacion'
                self.publish_status()
                return
            self.publish_stop()
            self.phase = 'conteo_sin_ruta'
            self.publish_status()
            return

        if self.phase == 'inspeccion':
            self.publish_arm_pose(f"estacion_{MISSION_ROUTE[self.waypoint_index].inspection_station}")
            self.publish_stop()
            current = MISSION_ROUTE[self.waypoint_index]
            if self.get_clock().now().nanoseconds >= self.inspection_until_ns:
                self.return_to_route(current)
            self.publish_status(current)
            return

        if self.phase == 'calibrando_estacion_1':
            # La misión no publica juntas aquí: el panel manual conserva el control.
            current = MISSION_ROUTE[self.waypoint_index]
            self.publish_stop()
            self.publish_status(current)
            return

        if self.phase == 'regreso_ruta':
            self.publish_arm_pose('reposo')
            self.publish_stop()
            current = MISSION_ROUTE[self.waypoint_index]
            if self.get_clock().now().nanoseconds < self.arm_settle_until_ns:
                self.publish_status(current)
                return
            if self.turn_to_target(current):
                self.start_next_leg()
            return

        if self.phase == 'evitando':
            current = MISSION_ROUTE[self.waypoint_index]
            if self.turn_to_target(current):
                self.phase = 'ruta'
            return

        if self.waypoint_index >= len(MISSION_ROUTE):
            self.phase = 'completa'
            self.publish_arm_pose('reposo')
            self.publish_stop()
            self.publish_status()
            return

        self.phase = 'ruta'
        self.publish_arm_pose('reposo')
        # Mientras se ajusta navegación, la cinta negra es la única autoridad:
        # no salta a estaciones, puntos geométricos ni acciones del brazo.
        if self.get_parameter('line_follow_only').value:
            if self.red_station_marker or self.red_station_event:
                self.red_station_event = False
                # La primera barra roja corresponde a celda 1 y la segunda a
                # celda 2. Después se conserva la última postura disponible.
                self.active_inspection_station = min(
                    self.completed_station_count + 1, 2)
                delay = self.get_parameter(
                    'red_station_2_delay_sec' if self.active_inspection_station == 2
                    else 'red_station_delay_sec').value
                self.station_stop_due = time.monotonic() + delay
                self.phase = 'conteo_estacion'
                self.get_logger().info(
                    f'Barra roja detectada: parada total en {delay:.1f} segundos.')
                self.publish_status()
                return
            if self.follow_black_line(1.0):
                self.phase = 'siguiendo_cinta'
                self.publish_status()
                return
            self.publish_stop()
            self.phase = 'esperando_linea_negra'
            self.publish_status()
            return

        waypoint = MISSION_ROUTE[self.waypoint_index]
        dx = waypoint.x - self.x
        dy = waypoint.y - self.y
        distance = hypot(dx, dy)
        position_tolerance = self.get_parameter('position_tolerance_m').value
        yaw_tolerance = self.get_parameter('yaw_tolerance_rad').value

        # La barra azul confirma una estación cuando el chasis ya está cerca
        # de su punto nominal. Evita que una barra lejana adelante la inspección.
        if (waypoint.inspection_station is not None and self.blue_station_marker and
                distance <= self.get_parameter('blue_marker_stop_distance_m').value):
            self.start_station_action(waypoint)
            self.publish_status(waypoint)
            return

        if distance <= position_tolerance:
            if waypoint.yaw is not None:
                yaw_error = wrap_angle(waypoint.yaw - self.yaw)
                if abs(yaw_error) > yaw_tolerance:
                    command = Twist()
                    command.angular.z = max(-self.get_parameter('max_angular_radps').value,
                                            min(self.get_parameter('max_angular_radps').value,
                                                2.0 * yaw_error))
                    self.command_publisher.publish(command)
                    self.publish_status(waypoint)
                    return
            if waypoint.inspection_station is None:
                self.waypoint_index += 1
            else:
                self.start_station_action(waypoint)
            self.publish_status(waypoint)
            return

        # Antes de la primera celda no existe navegación por puntos: la cámara
        # es la única autoridad. Si no ve cinta negra, el robot se detiene.
        if self.following_first_black_line():
            station_1 = MISSION_ROUTE[self.first_station_index]
            if (self.blue_station_marker and
                    self.line_route_progress_m >=
                    self.get_parameter('line_station_min_progress_m').value):
                self.waypoint_index = self.first_station_index
                self.start_station_action(station_1)
                self.publish_status(station_1)
                return
            if self.follow_black_line(distance):
                self.publish_status(waypoint)
                return
            self.publish_stop()
            self.phase = 'esperando_linea_negra'
            self.publish_status(waypoint)
            return

        desired_yaw = atan2(dy, dx)
        yaw_error = wrap_angle(desired_yaw - self.yaw)
        max_linear = self.get_parameter('max_linear_mps').value
        max_angular = self.get_parameter('max_angular_radps').value
        command = Twist()
        # No avanza si todavía apunta demasiado lejos del siguiente tramo.
        if abs(yaw_error) < 0.65:
            command.linear.x = min(max_linear, 0.55 * distance)
        # En esta etapa la ruta geométrica es la única autoridad de movimiento.
        # La visión continúa publicando negro/azul para verificar la cámara, pero
        # no puede desviar el chasis hacia otra parte de la cinta.
        route_turn = 1.45 * yaw_error
        command.angular.z = max(-max_angular, min(max_angular, route_turn))
        self.command_publisher.publish(command)
        self.publish_status(waypoint)

    def destroy_node(self):
        self.publish_stop()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = MissionController()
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
