"""Visualiza telemetría física en Gazebo; nunca publica órdenes al robot."""
import json
import math
import time
import rclpy
from rclpy.node import Node
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Range
from std_msgs.msg import Float64, String
from ros_gz_interfaces.srv import SetEntityPose


class RouteProgress:
    """Progreso aproximado por la ruta nominal a partir del desplazamiento físico."""
    def __init__(self, segments):
        self.segments = []
        self.length = 0.0
        self.progress = 0.0
        self.last = None
        self.last_heading = None
        self.display_heading = None
        for x1, y1, x2, y2 in segments:
            length = math.hypot(x2-x1, y2-y1)
            if length > 1e-6:
                self.segments.append((self.length, length, x1, y1, x2, y2))
                self.length += length
        if not self.segments:
            raise ValueError('La ruta no contiene segmentos válidos')

    def position_at(self, progress):
        progress = max(0.0, min(progress, self.length))
        for start, length, x1, y1, x2, y2 in self.segments:
            if progress <= start + length:
                t = (progress-start)/length
                return x1+t*(x2-x1), y1+t*(y2-y1)
        return self.segments[-1][4:6]

    def nearest_progress(self, x, y):
        best = None
        for start, length, x1, y1, x2, y2 in self.segments:
            t = max(0.0, min(1.0, ((x-x1)*(x2-x1)+(y-y1)*(y2-y1))/(length*length)))
            d = math.hypot(x-(x1+t*(x2-x1)), y-(y1+t*(y2-y1)))
            if best is None or d < best[0]:
                best = d, start+t*length
        return best[1]

    def update(self, x, y, velocity, measured_heading=None, angular_velocity=0.0, gain=1.0):
        distance = 0.0
        if self.last is not None:
            distance = math.hypot(x-self.last[0], y-self.last[1])
            # Evita saltos de odometría y no transforma ruido en movimiento.
            if .0001 < distance <= .20:
                self.progress = max(0.0, min(self.length, self.progress + gain*(-distance if velocity < -.003 else distance)))
        self.last = (x, y)
        px, py = self.position_at(self.progress)
        # Mirar por delante redondea las transiciones entre segmentos cortos.
        ahead_x, ahead_y = self.position_at(min(self.progress + .08, self.length))
        if math.hypot(ahead_x-px, ahead_y-py) < 1e-6:
            bx, by = self.position_at(max(0, self.progress-.08))
            heading = math.atan2(py-by, px-bx)
        else:
            heading = math.atan2(ahead_y-py, ahead_x-px)
        if self.display_heading is None or distance > .001:
            self.display_heading = heading
        elif measured_heading is not None and self.last_heading is not None and abs(angular_velocity) > .05:
            delta = math.atan2(math.sin(measured_heading-self.last_heading), math.cos(measured_heading-self.last_heading))
            self.display_heading += delta
        self.last_heading = measured_heading
        return px, py, self.display_heading


def project_near_route(x, y, heading, segments, max_distance=0.20, weight=0.65):
    """Corrige solo desviaciones laterales pequeñas en segmentos compatibles con el rumbo."""
    best = None
    for x1, y1, x2, y2 in segments:
        dx, dy = x2-x1, y2-y1
        length2 = dx*dx + dy*dy
        if length2 < 1e-9:
            continue
        angle_error = math.atan2(math.sin(heading-math.atan2(dy, dx)), math.cos(heading-math.atan2(dy, dx)))
        if abs(angle_error) > math.radians(65):
            continue
        t = max(0.0, min(1.0, ((x-x1)*dx + (y-y1)*dy)/length2))
        px, py = x1+t*dx, y1+t*dy
        distance = math.hypot(x-px, y-py)
        if distance <= max_distance and (best is None or distance < best[0]):
            best = distance, px, py
    if best is None:
        return x, y, False
    return x + weight*(best[1]-x), y + weight*(best[2]-y), True


class DigitalTwin(Node):
    def __init__(self):
        super().__init__('digital_twin')
        for name, value in [('origin_x', 0.35), ('origin_y', -0.10), ('origin_yaw', 0.0),
                            ('origin_z', 0.0135), ('route_file', ''), ('station2_gain', 1.2), ('turret_zero', 90.0),
                            ('shoulder_zero', 120.0), ('elbow_zero', 180.0),
                            ('turret_sign', 1.0), ('shoulder_sign', 1.0), ('elbow_sign', 1.0)]:
            self.declare_parameter(name, value)
        self.client = self.create_client(SetEntityPose, '/world/assemblyscout_inspection_cell/set_pose')
        self.arm_publishers = {joint: self.create_publisher(Float64, '/digital_twin/arm/' + joint, 10)
                           for joint in ('turret', 'shoulder', 'elbow')}
        self.create_subscription(Odometry, '/physical/odom', self.odom, 10)
        self.create_subscription(String, '/physical/esp32_state', self.arm, 10)
        self.create_subscription(String, '/physical/line/status', self.line_status, 10)
        route_file = self.get_parameter('route_file').value
        self.route_tracker = RouteProgress(json.loads(open(route_file).read())) if route_file else None
        self.current_station, self.current_phase = 0, ''
        self.anchored_stations = set()
        self.ranges = {}
        self.sensor_publisher = self.create_publisher(String, '/digital_twin/proximity', 10)
        for name in ('front', 'right'):
            self.create_subscription(Range, '/physical/range/' + name,
                                     lambda msg, n=name: self.range_reading(n, msg), 10)
        self.create_timer(.5, self.publish_ranges)
        self.map_dx = 0.0
        self.map_dy = 0.0
        self.map_yaw = 0.0
        self.last_mapped = None
        self.last_displacement = None
        self.corrected_stations = set()
        self.last_pose_time = 0.0
        self.pending = None
        self.odom_origin = None
        self.pending_started = 0.0
        self.last_odom_received = None
        self.last_diagnostic = 0.0
        self.latest_sensors = None
        self.last_sensor_time = None
        self.create_timer(2.0, self.check_telemetry)
        self.get_logger().info('Gemelo escuchando /physical/odom y /physical/esp32_state; solo visualización.')

    def odom(self, msg):
        now = self.get_clock().now().nanoseconds * 1e-9
        self.last_odom_received = now
        if now - self.last_pose_time < 0.1 or not self.client.service_is_ready():
            return
        if self.pending is not None:
            if not self.pending.done():
                if now - self.pending_started < 2.0:
                    return
                self.get_logger().warning('Gazebo no respondió al actualizar la posición; reintentando.')
                self.pending.cancel()
            else:
                try:
                    if not self.pending.result().success:
                        self.get_logger().warning('Gazebo rechazó la posición del gemelo.')
                except Exception as error:
                    self.get_logger().warning(f'Error al actualizar el gemelo: {error}')
            self.pending = None
        p = msg.pose.pose
        q = p.orientation
        values = (p.position.x, p.position.y, q.x, q.y, q.z, q.w)
        if not all(math.isfinite(v) for v in values) or abs(sum(v*v for v in values[2:]) - 1.0) > 0.05:
            return
        heading = math.atan2(2*(q.w*q.z + q.x*q.y), 1-2*(q.y*q.y + q.z*q.z))
        if self.odom_origin is None:
            self.odom_origin = (p.position.x, p.position.y, heading)
            self.get_logger().info('Referencia inicial del gemelo fijada con la primera odometría.')
        ox, oy, initial_heading = self.odom_origin
        angle = self.get_parameter('origin_yaw').value - initial_heading + getattr(self, 'map_yaw', 0.0)
        c, s = math.cos(angle), math.sin(angle)
        req = SetEntityPose.Request()
        req.entity.name = 'assemblyscout_twin'
        req.entity.type = 2
        dx, dy = p.position.x-ox, p.position.y-oy
        req.pose.position.x = self.get_parameter('origin_x').value + c*dx - s*dy + getattr(self, 'map_dx', 0.0)
        req.pose.position.y = self.get_parameter('origin_y').value + s*dx + c*dy + getattr(self, 'map_dy', 0.0)
        req.pose.position.z = self.get_parameter('origin_z').value
        # Rotación del sistema de odometría hacia el sistema del mundo.
        sz, cz = math.sin(angle/2), math.cos(angle/2)
        req.pose.orientation.x = cz*q.x - sz*q.y
        req.pose.orientation.y = cz*q.y + sz*q.x
        req.pose.orientation.z = cz*q.z + sz*q.w
        req.pose.orientation.w = cz*q.w - sz*q.z
        tracker = getattr(self, 'route_tracker', None)
        if tracker is not None:
            station, phase = self.current_station, self.current_phase
            gain = self.get_parameter('station2_gain').value if station == 1 or (station == 2 and phase == 'conteo') else 1.0
            x, y, route_heading = tracker.update(p.position.x, p.position.y, msg.twist.twist.linear.x,
                                                  heading, msg.twist.twist.angular.z, max(1.0, min(1.5, gain)))
            req.pose.position.x, req.pose.position.y = x, y
            req.pose.orientation.x = req.pose.orientation.y = 0.0
            req.pose.orientation.z, req.pose.orientation.w = math.sin(route_heading/2), math.cos(route_heading/2)
        self.last_displacement = (dx, dy, initial_heading)
        self.last_mapped = (req.pose.position.x, req.pose.position.y, heading + angle)
        self.pending = self.client.call_async(req)
        self.pending_started = now
        self.last_pose_time = now
        if now - self.last_diagnostic >= 3.0:
            target_heading = math.degrees(math.atan2(2*(req.pose.orientation.w*req.pose.orientation.z + req.pose.orientation.x*req.pose.orientation.y), 1-2*(req.pose.orientation.y**2 + req.pose.orientation.z**2)))
            self.get_logger().info(f'ODOM física x={p.position.x:.2f} y={p.position.y:.2f} rumbo={math.degrees(heading):.1f}°; gemelo objetivo x={req.pose.position.x:.2f} y={req.pose.position.y:.2f} rumbo={target_heading:.1f}°')
            sensors = getattr(self, 'latest_sensors', None)
            sensor_time = getattr(self, 'last_sensor_time', None)
            if sensors is not None and sensor_time is not None:
                age = time.monotonic() - sensor_time
                self.get_logger().info(f'SENSORES edad={age:.2f}s encoder_izq={sensors.get("left_ticks")} encoder_der={sensors.get("right_ticks")} giro_imu_z={sensors.get("imu", {}).get("gz_dps")} grados/s')
            self.last_diagnostic = now

    def check_telemetry(self):
        now = self.get_clock().now().nanoseconds * 1e-9
        if self.last_odom_received is None or now - self.last_odom_received > 3.0:
            self.get_logger().warning('Sin odometría física reciente: el gemelo no puede seguir al robot.')

    def range_reading(self, name, msg):
        value = float(msg.range)
        valid = math.isfinite(value) and msg.min_range <= value <= msg.max_range
        self.ranges[name] = (value if valid else None, time.monotonic())
        self.get_logger().info(f'Sensor {name}: {value:.3f} m' if valid else f'Sensor {name}: sin lectura válida')

    def publish_ranges(self):
        sensors = {}
        for name in ('front', 'right'):
            value, received = self.ranges.get(name, (None, 0))
            valid = value is not None and time.monotonic() - received <= 2.0
            sensors[name] = {'has_reading': valid, 'in_range': valid,
                             'state': ('blocked' if value < .20 else 'free') if valid else 'unknown',
                             'min_distance_m': value if valid else None}
        self.sensor_publisher.publish(String(data=json.dumps({'sensors': sensors})))

    def line_status(self, msg):
        try:
            status = json.loads(msg.data)
            station, phase = int(status['celda']), status['fase']
        except (KeyError, TypeError, ValueError):
            return
        previous = self.current_station
        self.current_station, self.current_phase = station, phase
        tracker = self.route_tracker
        if tracker is None:
            return
        if station == 0 and previous > 0:
            tracker.progress, tracker.last, tracker.last_heading, tracker.display_heading = 0.0, None, None, None
            self.anchored_stations.clear()
        if station in (1, 2) and phase == 'parada' and station not in self.anchored_stations:
            if self.last_odom_received is None or self.get_clock().now().nanoseconds * 1e-9 - self.last_odom_received > 1.0:
                return
            x, y = ((.9, .45) if station == 1 else (2.45, -.55))
            tracker.progress = tracker.nearest_progress(x, y)
            self.anchored_stations.add(station)

    def station_observation(self, msg):
        """Usa una estación confirmada como observación aproximada, nunca como orden."""
        try:
            status = json.loads(msg.data)
            station = int(status['celda'])
            phase = status['fase']
        except (KeyError, TypeError, ValueError):
            return
        if station == 0:
            self.corrected_stations.clear()
        if station not in (1, 2) or phase != 'parada' or station in self.corrected_stations:
            return
        if self.last_mapped is None or self.last_displacement is None:
            return
        now = self.get_clock().now().nanoseconds * 1e-9
        if self.last_odom_received is None or now-self.last_odom_received > 1.0:
            return
        self.corrected_stations.add(station)
        # Las marcas forman parte del mapa; la posición del chasis al parar es aproximada.
        target_x, target_y, target_yaw = ((.9, .45, math.pi/2) if station == 1 else (2.45, -.55, -math.pi/2))
        x, y, yaw = self.last_mapped
        error = math.hypot(target_x-x, target_y-y)
        yaw_error = math.atan2(math.sin(target_yaw-yaw), math.cos(target_yaw-yaw))
        if error > .30 or abs(yaw_error) > math.radians(25):
            self.get_logger().warning(f'Celda {station}: referencia rechazada; diferencia {error:.2f} m, {math.degrees(yaw_error):.1f}°.')
            return
        dx, dy, initial_heading = self.last_displacement
        old_angle = self.get_parameter('origin_yaw').value - initial_heading + self.map_yaw
        delta_yaw = .25*yaw_error
        new_angle = old_angle + delta_yaw
        # Al rotar el marco, conservar la posición salvo la pequeña corrección de marca.
        self.map_dx += ((math.cos(old_angle)-math.cos(new_angle))*dx
                        - (math.sin(old_angle)-math.sin(new_angle))*dy + .25*(target_x-x))
        self.map_dy += ((math.sin(old_angle)-math.sin(new_angle))*dx
                        + (math.cos(old_angle)-math.cos(new_angle))*dy + .25*(target_y-y))
        self.map_yaw += delta_yaw
        self.get_logger().info(f'Celda {station}: corrección limitada de referencia {error*.25:.3f} m, {math.degrees(delta_yaw):.1f}°; odometría y giros permanecen activos.')

    def arm(self, msg):
        try:
            state = json.loads(msg.data)
            self.latest_sensors = state
            self.last_sensor_time = time.monotonic()
            arm = state['arm']
            for joint, pub in self.arm_publishers.items():
                degrees = float(arm[joint + '_deg'])
                if not math.isfinite(degrees) or not 0 <= degrees <= 180:
                    continue
                zero = self.get_parameter(joint + '_zero').value
                sign = self.get_parameter(joint + '_sign').value
                pub.publish(Float64(data=math.radians((degrees-zero)*sign)))
        except (ValueError, TypeError, KeyError):
            return


def main():
    rclpy.init()
    node = DigitalTwin()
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
