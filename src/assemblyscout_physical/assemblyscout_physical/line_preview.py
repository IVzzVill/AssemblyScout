"""Visor de cinta real y controlador opcional, sin abrir directamente serial."""
import json
import math
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4
import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from cv_bridge import CvBridge
from geometry_msgs.msg import Twist
from sensor_msgs.msg import Image
from nav_msgs.msg import Odometry
from std_msgs.msg import Float64, String
from assemblyscout_autonomy.line_vision import analyze_frame
from .line_control import LineControl
from .station_arm import INSPECTION_WAIT_SECONDS, HomeSequence, StationArm, capture_due, cell_offsets, inspection_wait
from .physical_markers import detect_marker, MarkerConfirmation
from .physical_evasion import PhysicalEvasion
from .pose_store import load_poses
from .station_arm import HOME_DEG


class LinePreview(Node):
    def __init__(self):
        super().__init__('physical_line_preview')
        self.declare_parameter('drive', False)
        self.declare_parameter('auto_inspection', False)
        self.declare_parameter('calibration_mode', False)
        self.declare_parameter('final_turn_direction', -1)
        self.declare_parameter('speed', 0.037)
        self.declare_parameter('station1_delay', 1.5)
        self.declare_parameter('station2_delay', 3.0)
        self.declare_parameter('final_delay', 18.0)
        self.declare_parameter('station1_distance', 0.12)
        self.declare_parameter('station2_distance', 0.12)
        self.drive = self.get_parameter('drive').value
        self.calibration_mode = self.get_parameter('calibration_mode').value
        self.auto_inspection = self.get_parameter('auto_inspection').value and not self.calibration_mode
        if self.calibration_mode and not self.drive:
            raise ValueError('calibration_mode requiere drive:=true')
        self.poses = load_poses() if self.drive and self.auto_inspection else None
        self.calibration_saved_station = None
        self.home_targets_since = None
        speed = float(self.get_parameter('speed').value)
        delays = tuple(float(self.get_parameter(k).value) for k in ('station1_delay', 'station2_delay'))
        distances = tuple(float(self.get_parameter(k).value) for k in ('station1_distance', 'station2_distance'))
        final_delay = float(self.get_parameter('final_delay').value)
        if not math.isfinite(speed) or not 0 < speed <= 0.085 or not all(math.isfinite(d) and d > 0 for d in delays):
            raise ValueError('Velocidad: 0 < speed <= 0.085; tiempos positivos y finitos.')
        if not all(math.isfinite(d) and 0.0 < d <= 0.3 for d in distances):
            raise ValueError('Distancias deben estar entre 0 y 0.3 m.')
        if not math.isfinite(final_delay) or not 0.0 < final_delay <= 30.0:
            raise ValueError('final_delay debe estar entre 0 y 30 segundos.')
        direction = self.get_parameter('final_turn_direction').value
        if direction not in (-1, 1):
            raise ValueError('final_turn_direction debe ser 1 o -1')
        self.control = LineControl(speed, delays, distances=distances, turn_direction=direction, final_delay=final_delay, require_marker_odom=self.drive)
        self.marker_confirmation = MarkerConfirmation()
        self.evasion = PhysicalEvasion()
        self.station_arm = StationArm()
        self.inspection_frame = None
        self.inspection_run_id = uuid4().hex[:12]
        self.inspection_time = -math.inf
        self.arm_started = None
        self.photo_saved = False
        self.capture_attempted = False
        self.photo_message = ''
        self.photo_at = None
        self.home_at = None
        self.home_sequence = HomeSequence()
        self.enabled = not self.drive
        self.bridge = CvBridge()
        self.frame = self.debug = None
        self.reading = {}
        self.image_time = self.state_time = -math.inf
        self.last_render_time = -math.inf
        self.last_debug_time = -math.inf
        self.last_frame_processing = 0.0
        self.last_slow_frame_warning = -math.inf
        self.camera_stale = False
        self.ranges = None
        self.pose = None
        self.odom_stopped = False
        self.pose_time = -math.inf
        self.create_subscription(Odometry, "/physical/odom", self.odometry, 1)
        self.cmd = self.create_publisher(Twist, '/physical/line/cmd_vel', 1)
        self.arm_cmd = {joint: self.create_publisher(
            Float64, f'/assemblyscout/arm/{joint}_position', 10)
            for joint in ('turret', 'shoulder', 'elbow')}
        self.status = self.create_publisher(String, '/physical/line/status', 10)
        self.images = self.create_publisher(Image, '/physical/line/debug_image', 1)
        camera_qos = QoSProfile(history=HistoryPolicy.KEEP_LAST, depth=1,
                                reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Image, '/assemblyscout/base/camera/image', self.image, camera_qos)
        if self.drive:
            self.create_subscription(Image, '/assemblyscout/arm/camera/image', self.inspection_image, camera_qos)
            cv2.namedWindow('Yuji - Inspeccion', cv2.WINDOW_NORMAL)
            cv2.resizeWindow('Yuji - Inspeccion', 640, 480)
        self.create_subscription(String, '/physical/esp32_state', self.state, 10)
        if self.calibration_mode:
            self.create_subscription(String, '/physical/calibration/saved', self.calibration_saved, 10)
        cv2.namedWindow('AssemblyScout - Cinta real', cv2.WINDOW_NORMAL)
        cv2.resizeWindow('AssemblyScout - Cinta real', 1280, 580)
        self.create_timer(0.05, self.tick)
        self.get_logger().info('Mision iniciada: contador de marcas a cero.')

    def image(self, message):
        started = time.monotonic()
        try:
            frame = self.bridge.imgmsg_to_cv2(message, 'bgr8')
            if frame.shape[:2] != (480, 640):
                frame = cv2.resize(frame, (640, 480), interpolation=cv2.INTER_LINEAR)
            debug_due = self.debug is None or started - self.last_debug_time >= .2
            result = analyze_frame(frame, return_debug=debug_due, detect_station=False)
            if debug_due:
                reading, debug = result
            else:
                reading, debug = result, self.debug
            marker = detect_marker(frame, final=self.control.station == 2 and self.control.phase == 'ruta')
            reading['marca_candidata'] = marker is not None
            reading['marca_estacion_roja'] = self.marker_confirmation.update(marker is not None)
            if debug_due:
                cv2.rectangle(debug, (0, 75), (640, 115), (0, 0, 0), -1)
                marker_label = ('MARCA CONFIRMADA' if reading['marca_estacion_roja'] else
                                'MARCA CANDIDATA' if marker is not None else 'SIN MARCA CONFIRMADA')
                cv2.putText(debug, marker_label, (15, 101), 0, .55, (0, 255, 255), 2)
                if marker is not None:
                    x, y, w, h = marker
                    cv2.rectangle(debug, (x, y), (x+w, y+h), (255, 255, 255), 2)
                self.last_debug_time = started
            self.frame, self.debug, self.reading = frame, debug, reading
            self.image_time = time.monotonic()
            self.last_frame_processing = self.image_time - started
            if self.last_frame_processing > .2 and self.image_time - self.last_slow_frame_warning >= 5.0:
                self.get_logger().warning(f'Procesamiento de cámara de ruta lento: {self.last_frame_processing:.2f} s por fotograma.')
                self.last_slow_frame_warning = self.image_time
        except Exception as error:
            self.get_logger().warning(f'Fotograma de ruta descartado: {error}')

    def inspection_image(self, message):
        try:
            self.inspection_frame = self.bridge.imgmsg_to_cv2(message, 'bgr8')
            self.inspection_time = time.monotonic()
        except Exception as error:
            self.inspection_time = -math.inf
            self.get_logger().warning(f'Yuji: {error}')

    def save_inspection(self, now):
        if self.inspection_frame is None or now-self.inspection_time > 0.5:
            self.photo_message = 'SIN IMAGEN YUJI RECIENTE'
            return False
        path = Path.home() / 'Downloads' / (f'inspeccion_celda{self.control.station}_'
               f'{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:6]}_run{self.inspection_run_id}.png')
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(path), self.inspection_frame):
                raise OSError('No se pudo escribir la imagen')
        except (OSError, cv2.error) as error:
            self.photo_message = 'ERROR AL GUARDAR FOTO'
            self.get_logger().error(str(error))
            return False
        self.photo_saved = True
        self.photo_at = now
        self.photo_message = 'FOTO GUARDADA EN DESCARGAS'
        self.get_logger().info(f'Foto guardada: {path}')
        return True

    def state(self, message):
        try:
            data = json.loads(message.data)
            values = [data.get(k) for k in ('front_m', 'right_m')]
            self.ranges = values if all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in values) else None
            self.state_time = time.monotonic()
            targets = data.get('arm')
            home = isinstance(targets, dict) and all(
                isinstance(targets.get(joint+'_deg'), (int, float))
                and abs(targets[joint+'_deg']-angle) < .2 for joint, angle in HOME_DEG.items())
            if home and self.calibration_saved_station == self.control.station:
                if self.home_targets_since is None:
                    self.home_targets_since = self.state_time
            else:
                self.home_targets_since = None
        except (ValueError, TypeError, AttributeError):
            self.ranges = None
            self.home_targets_since = None

    def calibration_saved(self, message):
        try:
            data = json.loads(message.data)
            if (self.calibration_mode and self.control.phase == 'parada'
                    and self.control.station in (1, 2) and data.get('station') == self.control.station):
                self.calibration_saved_station = self.control.station
                self.home_targets_since = None
        except (ValueError, TypeError, AttributeError):
            pass

    def odometry(self, message):
        p = message.pose.pose.position
        q = message.pose.pose.orientation
        yaw = math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))
        self.pose = (p.x, p.y, yaw)
        velocity = message.twist.twist.linear.x
        rotation = message.twist.twist.angular.z
        self.odom_stopped = (math.isfinite(velocity) and math.isfinite(rotation)
                             and abs(velocity) < .01 and abs(rotation) < .06)
        self.pose_time = time.monotonic()

    def stop(self):
        if self.drive:
            self.cmd.publish(Twist())

    def tick(self):
        now = time.monotonic()
        blocked = False
        if self.drive:
            if now-self.state_time > 0.5 or self.ranges is None:
                blocked = 'SENSORES SIN DATOS'
                self.home_targets_since = None
            elif self.ranges[0] < 0.08:
                blocked = 'OBSTACULO FRENTE'
            elif self.ranges[1] < 0.075:
                blocked = 'OBSTACULO DERECHA'
        fresh = now-self.image_time <= 0.5
        if not fresh and not self.camera_stale:
            self.get_logger().warning(f'Sin imagen reciente de la cámara de ruta; último procesamiento {self.last_frame_processing:.2f} s. Revisar cámara, USB y carga de la Raspberry.')
            self.camera_stale = True
        elif fresh and self.camera_stale:
            self.get_logger().info('Imagen de cámara de ruta recuperada.')
            self.camera_stale = False
        pose = self.pose if now-self.pose_time <= 0.3 else None
        nearby = self.ranges is not None and self.ranges[0] < .08
        evading = self.drive and (self.evasion.active or
                                   (self.control.phase == 'ruta' and self.enabled and nearby))
        previous_station = self.control.station
        if evading:
            if not self.enabled:
                linear, angular, label = self.evasion.fail('EVASION EN PAUSA')
            elif not fresh or self.ranges is None or now-self.state_time > .5:
                linear, angular, label = self.evasion.fail('EVASION: CAMARA O SENSORES SIN DATOS')
            else:
                line_visible = bool(self.reading.get('ruta_negra') and
                                    self.reading.get('confianza_ruta', 0) >= .6 and
                                    self.reading.get('franja_cercana') == 0)
                was_evading = self.evasion.active
                linear, angular, label = self.evasion.step(now, pose, *self.ranges, line_visible)
                if was_evading and not self.evasion.active:
                    self.control.reset_tracking()
        else:
            clear_for_resume = (self.ranges is not None and now-self.state_time <= .5 and
                                all(.12 <= distance <= 2.0 for distance in self.ranges))
            linear, angular, label = self.control.step(now, self.reading, fresh, self.enabled, blocked, pose,
                                                       allow_obstacle_resume=clear_for_resume,
                                                       search_clear=clear_for_resume if self.drive else True,
                                                       base_stopped=self.odom_stopped and pose is not None)
        if self.control.station != previous_station:
            self.get_logger().info(f'Marca confirmada {self.control.station}/3.')
        if self.drive:
            command = Twist()
            command.linear.x, command.angular.z = linear, angular
            self.cmd.publish(command)
        if self.station_arm.should_send(
                self.drive and self.auto_inspection, self.enabled, self.control.phase, self.control.station,
                blocked, now-self.image_time <= 0.5,
                all(pub.get_subscription_count() > 0 for pub in self.arm_cmd.values())):
            for joint, offset in cell_offsets(self.control.station, self.poses).items():
                self.arm_cmd[joint].publish(Float64(data=offset))
            self.station_arm.sent = True
            self.arm_started = now
            self.home_sequence = HomeSequence(self.poses[str(self.control.station)])
            self.get_logger().info(f'Orden de inspeccion celda {self.control.station}: {self.poses[str(self.control.station)]}')
        if capture_due(now, self.arm_started, self.station_arm.sent, self.capture_attempted,
                       self.drive and self.auto_inspection and self.enabled and self.control.phase == 'parada'
                       and self.control.station in (1, 2) and not blocked,
                       inspection_wait(self.poses[str(self.control.station)]) if self.poses and self.control.station in (1, 2) else INSPECTION_WAIT_SECONDS):
            self.capture_attempted = True
            self.save_inspection(now)
        home_permitted = (self.drive and self.auto_inspection and self.enabled and self.control.phase == 'parada'
                          and self.control.station in (1, 2) and self.photo_at is not None
                          and not blocked and all(pub.get_subscription_count() > 0
                                                  for pub in self.arm_cmd.values()))
        joint = self.home_sequence.next_joint(now, home_permitted)
        if joint is not None:
            self.arm_cmd[joint].publish(Float64(data=0.0))
            self.home_at = now
            self.get_logger().info(f'Orden HOME enviada a {joint}.')
        if (self.drive and self.auto_inspection and self.enabled and self.control.phase == 'parada'
                and self.control.station in (1, 2) and self.photo_saved
                and self.home_sequence.ready(now) and not blocked
                and now-self.image_time <= 0.5
                and all(pub.get_subscription_count() > 0 for pub in self.arm_cmd.values())):
            self.control.resume_station()
            self.station_arm = StationArm()
            self.home_sequence = HomeSequence()
            self.arm_started = self.photo_at = self.home_at = None
            self.photo_saved = self.capture_attempted = False
            self.photo_message = ''
            self.get_logger().info('Inspeccion terminada; continuando ruta.')
        if self.drive and self.control.phase == 'parada' and self.control.station in (1, 2):
            if self.calibration_mode:
                label = (f'CELDA {self.control.station}: GUARDADA - VUELVE A HOME'
                         if self.calibration_saved_station == self.control.station else
                         f'CELDA {self.control.station}: AJUSTE MANUAL - GUARDA POSE')
            elif not self.auto_inspection:
                label = f'CELDA {self.control.station}: AJUSTE MANUAL - BASE DETENIDA'
            elif not self.station_arm.sent:
                label = 'CELDA 1: ESPERANDO BRAZO / SENSORES'
            elif self.photo_at is None:
                label = ('FOTO FALLIDA - ENTER PARA REINTENTAR' if self.capture_attempted else
                         f'CELDA {self.control.station}: FOTO EN {max(0, inspection_wait(self.poses[str(self.control.station)])-(now-self.arm_started)):.1f} s')
            elif not self.home_sequence.ready(now):
                label = 'REGRESO A HOME POR ARTICULACIONES'
            else:
                label = 'HOME ORDENADO - ESPERANDO CONDICIONES'
        self.status.publish(String(data=json.dumps({'estado': label, 'celda': self.control.station, 'fase': self.control.phase,
            'calibracion': self.calibration_mode, 'habilitado': self.enabled, 'bloqueo': blocked,
            'imagen_reciente': fresh, 'velocidad': linear, 'giro': angular, 'motores': self.drive and self.enabled})))
        # Reducir el tráfico de las ventanas reenviadas por SSH sin descartar
        # imágenes entrantes utilizadas por el detector y el control.
        if now-self.last_render_time >= .1:
            self.last_render_time = now
            if self.frame is None:
                display = np.zeros((480, 1280, 3), dtype=np.uint8)
            else:
                display = np.hstack((cv2.resize(self.frame, (640, 480)), cv2.resize(self.debug, (640, 480))))
            banner = np.zeros((100, 1280, 3), dtype=np.uint8)
            mode = 'FISICO' if self.drive else 'SOLO VISION (sin motores)'
            cv2.putText(banner, f'{mode} | MARCAS {self.control.station}/3 | {label}', (12, 25), 0, 0.55, (0, 255, 255), 2)
            cv2.putText(banner, f'v={linear:.3f} m/s giro={angular:.3f} rad/s | Espacio: pausa | R: recuperar | Q: salir', (12, 55), 0, 0.55, (255, 255, 255), 1)
            hint = ('MARCA LISTA' if self.control.marker_ready else
                    'MARCA BLOQUEADA: esperar separacion y avanzar 12 cm')
            cv2.putText(banner, self.photo_message or hint, (12, 83), 0, 0.52, (255, 255, 255), 1)
            display = np.vstack((display, banner))
            cv2.imshow('AssemblyScout - Cinta real', display)
            if self.drive:
                yuji = (np.zeros((240, 320, 3), dtype=np.uint8) if self.inspection_frame is None
                        else self.inspection_frame.copy())
                age = '' if self.arm_started is None else f'{now-self.arm_started:.1f} s desde orden'
                cv2.putText(yuji, age, (5, 20), 0, 0.45, (0, 255, 255), 1)
                cv2.imshow('Yuji - Inspeccion', yuji)
            if self.images.get_subscription_count():
                self.images.publish(self.bridge.cv2_to_imgmsg(display, 'bgr8'))
        key = cv2.waitKey(1) & 255
        if key == ord(' ') :
            if self.control.phase == 'fin':
                if (fresh and not blocked and (not self.drive or (pose is not None and self.odom_stopped))
                        and self.control.restart_after_finish(pose)):
                    self.marker_confirmation = MarkerConfirmation()
                    self.evasion = PhysicalEvasion()
                    self.station_arm = StationArm()
                    self.home_sequence = HomeSequence()
                    self.inspection_run_id = uuid4().hex[:12]
                    self.arm_started = self.photo_at = self.home_at = None
                    self.photo_saved = self.capture_attempted = False
                    self.photo_message = ''
                    self.calibration_saved_station = None
                    self.home_targets_since = None
                    self.enabled = True
                    self.get_logger().info('Nueva vuelta iniciada; contador de marcas a cero.')
                else:
                    self.get_logger().warning('Nueva vuelta en espera: revise camara, sensores y parada.')
            elif self.control.cross_failed and self.control.cross_reason == 'SIN IMAGEN' and self.enabled:
                if now-self.image_time <= 0.5:
                    self.control.resume_image_interruption()
            elif (self.control.phase == 'parada' and self.enabled and not blocked
                  and now-self.image_time <= 0.5 and
                  ((self.calibration_mode and self.calibration_saved_station == self.control.station
                    and self.home_targets_since is not None and now-self.home_targets_since >= 12.0)
                   or (not self.calibration_mode and (not self.drive or not self.auto_inspection or (self.station_arm.sent and self.photo_saved
                                                 and self.home_sequence.ready(now)))))):
                self.control.resume_station()
            elif self.control.phase == 'parada' and self.enabled:
                pass
            else:
                self.enabled = not self.enabled
            self.stop()
        elif key in (ord('r'), ord('R')):
            clear = (self.ranges is not None and now-self.state_time <= .5
                     and all(.12 <= distance <= 2.0 for distance in self.ranges))
            if self.enabled and not blocked and self.control.recover_telemetry_interruption(fresh, pose, clear):
                self.get_logger().info('Recuperación manual activada: datos de cámara, odometría y sensores disponibles.')
            else:
                self.get_logger().warning('No se puede recuperar: revisa imagen, odometría y sensores; o no hay interrupción pendiente.')
            self.stop()
        elif key in (10, 13) and self.drive and self.control.phase == 'parada' and self.control.station in (1, 2) and self.capture_attempted and not self.photo_saved:
            self.save_inspection(now)
        elif key in (ord('q'), ord('Q'), 27) or cv2.getWindowProperty('AssemblyScout - Cinta real', cv2.WND_PROP_VISIBLE) < 1:
            self.stop()
            raise KeyboardInterrupt


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = LinePreview()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            if rclpy.ok():
                node.stop()
            node.destroy_node()
        cv2.destroyAllWindows()
        if rclpy.ok():
            rclpy.shutdown()
