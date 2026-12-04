"""Visor de cinta real y controlador opcional, sin abrir directamente serial."""
import json
import math
import time
import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from cv_bridge import CvBridge
from geometry_msgs.msg import Twist
from sensor_msgs.msg import Image
from nav_msgs.msg import Odometry
from std_msgs.msg import String
from assemblyscout_autonomy.line_vision import analyze_frame
from .line_control import LineControl


class LinePreview(Node):
    def __init__(self):
        super().__init__('physical_line_preview')
        self.declare_parameter('drive', False)
        self.declare_parameter('speed', 0.04)
        self.declare_parameter('station1_delay', 5.0)
        self.declare_parameter('station2_delay', 3.0)
        self.drive = self.get_parameter('drive').value
        speed = float(self.get_parameter('speed').value)
        delays = tuple(float(self.get_parameter(k).value) for k in ('station1_delay', 'station2_delay'))
        if not math.isfinite(speed) or not 0 < speed <= 0.085 or not all(math.isfinite(d) and d > 0 for d in delays):
            raise ValueError('Velocidad: 0 < speed <= 0.085; tiempos positivos y finitos.')
        self.control = LineControl(speed, delays)
        self.enabled = not self.drive
        self.bridge = CvBridge()
        self.frame = self.debug = None
        self.reading = {}
        self.image_time = self.state_time = -math.inf
        self.ranges = None
        self.pose = None
        self.pose_time = -math.inf
        self.create_subscription(Odometry, "/physical/odom", self.odometry, 1)
        self.cmd = self.create_publisher(Twist, '/physical/line/cmd_vel', 1)
        self.status = self.create_publisher(String, '/physical/line/status', 10)
        self.images = self.create_publisher(Image, '/physical/line/debug_image', 1)
        self.create_subscription(Image, '/assemblyscout/base/camera/image', self.image, qos_profile_sensor_data)
        self.create_subscription(String, '/physical/esp32_state', self.state, 10)
        cv2.namedWindow('AssemblyScout - Cinta real', cv2.WINDOW_NORMAL)
        cv2.resizeWindow('AssemblyScout - Cinta real', 1280, 580)
        self.create_timer(0.05, self.tick)

    def image(self, message):
        try:
            frame = self.bridge.imgmsg_to_cv2(message, 'bgr8')
            reading, debug = analyze_frame(frame, return_debug=True)
            self.frame, self.debug, self.reading = frame, debug, reading
            self.image_time = time.monotonic()
        except Exception as error:
            self.image_time = -math.inf
            self.get_logger().warning(str(error))

    def state(self, message):
        try:
            data = json.loads(message.data)
            values = [data.get(k) for k in ('front_m', 'right_m')]
            self.ranges = values if all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in values) else None
            self.state_time = time.monotonic()
        except (ValueError, TypeError, AttributeError):
            self.ranges = None

    def odometry(self, message):
        p = message.pose.pose.position
        q = message.pose.pose.orientation
        yaw = math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))
        self.pose = (p.x, p.y, yaw)
        self.pose_time = time.monotonic()

    def stop(self):
        if self.drive:
            self.cmd.publish(Twist())

    def tick(self):
        now = time.monotonic()
        blocked = self.drive and (now-self.state_time > 0.5 or self.ranges is None or min(self.ranges) < 0.09)
        linear, angular, label = self.control.step(now, self.reading, now-self.image_time <= 0.5, self.enabled, blocked, self.pose if now-self.pose_time <= 0.3 else None)
        if self.drive:
            command = Twist()
            command.linear.x, command.angular.z = linear, angular
            self.cmd.publish(command)
        self.status.publish(String(data=json.dumps({'estado': label, 'celda': self.control.station, 'velocidad': linear, 'giro': angular, 'motores': self.drive and self.enabled})))
        if self.frame is None:
            display = np.zeros((480, 1280, 3), dtype=np.uint8)
        else:
            display = np.hstack((cv2.resize(self.frame, (640, 480)), cv2.resize(self.debug, (640, 480))))
        banner = np.zeros((100, 1280, 3), dtype=np.uint8)
        mode = 'FISICO' if self.drive else 'SOLO VISION (sin motores)'
        cv2.putText(banner, f'{mode} | {label}', (12, 25), 0, 0.65, (0, 255, 255), 2)
        cv2.putText(banner, f'v={linear:.3f} m/s giro={angular:.3f} rad/s | Espacio: pausa/inicio | R: reiniciar | Q: salir', (12, 55), 0, 0.55, (255, 255, 255), 1)
        cv2.putText(banner, 'Verde: cinta azul aceptada. Rojo: marca cercana. Paradas de prueba: 7 s; aun sin inspeccion del brazo.', (12, 83), 0, 0.52, (255, 255, 255), 1)
        display = np.vstack((display, banner))
        cv2.imshow('AssemblyScout - Cinta real', display)
        self.images.publish(self.bridge.cv2_to_imgmsg(display, 'bgr8'))
        key = cv2.waitKey(1) & 255
        if key == ord(' ') :
            self.enabled = not self.enabled
            self.stop()
        elif key in (ord('r'), ord('R')):
            self.control.reset()
            self.enabled = not self.drive
            self.stop()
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
