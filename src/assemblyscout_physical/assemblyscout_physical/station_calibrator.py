"""Ajuste manual de poses con la base detenida en una celda."""
import json
import math
import select
import sys
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import Float64, String

from .pose_store import default_path, save_pose, validate_pose
from .station_arm import HOME_DEG


def ready(status, status_age, state_age):
    return (isinstance(status, dict) and 0 <= status_age <= 1 and 0 <= state_age <= 1
            and status.get('calibracion') is True and status.get('habilitado') is True
            and status.get('fase') == 'parada' and status.get('celda') in (1, 2)
            and status.get('bloqueo') is False and status.get('imagen_reciente') is True
            and status.get('velocidad') == 0 and status.get('giro') == 0)


class StationCalibrator(Node):
    def __init__(self):
        super().__init__('station_calibrator')
        self.status_data = None
        self.status_time = self.state_time = -math.inf
        self.pose = None
        self.pending = {}
        self.arm = {joint: self.create_publisher(Float64, f'/assemblyscout/arm/{joint}_position', 10)
                    for joint in HOME_DEG}
        self.saved = self.create_publisher(String, '/physical/calibration/saved', 10)
        self.create_subscription(String, '/physical/line/status', self.status_cb, 10)
        self.create_subscription(String, '/physical/esp32_state', self.state_cb, 10)

    def status_cb(self, msg):
        try:
            self.status_data = json.loads(msg.data)
            self.status_time = time.monotonic()
        except (ValueError, TypeError):
            self.status_data = None

    def state_cb(self, msg):
        try:
            arm = json.loads(msg.data)['arm']
            self.pose = validate_pose({joint: arm[joint + '_deg'] for joint in HOME_DEG})
            self.state_time = time.monotonic()
            self.pending = {joint: target for joint, target in self.pending.items()
                            if abs(self.pose[joint] - target) > .2}
        except (ValueError, TypeError, KeyError):
            self.pose = None

    def permitted(self):
        now = time.monotonic()
        return self.pose is not None and ready(self.status_data, now-self.status_time, now-self.state_time)

    def execute(self, command):
        parts = command.strip().lower().split()
        if not parts:
            return True
        if parts == ['salir']:
            return False
        if parts == ['estado']:
            print(f'Celda: {(self.status_data or {}).get("celda", "?")} | Ultimas ordenes: {self.pose} | Ajuste permitido: {self.permitted()}', flush=True)
            return True
        if not self.permitted():
            print('Espera a que el robot este detenido en una celda, con camara y sensores activos.', flush=True)
            return True
        if parts == ['guardar']:
            if self.pending:
                print('Espera la confirmacion de las ultimas ordenes del ESP32.', flush=True)
            elif self.saved.get_subscription_count() == 0:
                print('No se encuentra el controlador de calibracion.', flush=True)
            else:
                try:
                    station = self.status_data['celda']
                    save_pose(station, self.pose)
                    self.saved.publish(String(data=json.dumps({'station': station})))
                    print(f'Guardada celda {station}: {self.pose} en {default_path()}', flush=True)
                    print('Regresa a HOME: t 90, h 120, c 180; espera al menos 12 s y confirma que termino; pulsa Espacio en la ventana.', flush=True)
                except (OSError, ValueError) as error:
                    print(f'No se pudo guardar: {error}', flush=True)
            return True
        joints = {'t': 'turret', 'h': 'shoulder', 'c': 'elbow'}
        if len(parts) != 2 or parts[0] not in joints:
            print('Usa t ANGULO, h ANGULO, c ANGULO, estado, guardar o salir.', flush=True)
            return True
        joint = joints[parts[0]]
        try:
            target = float(parts[1])
            validate_pose({**self.pose, joint: target})
        except ValueError:
            print('Angulo invalido: torreta 10–180; hombro y codo 20–180.', flush=True)
            return True
        if self.arm[joint].get_subscription_count() == 0:
            print('No hay conexion con el control del brazo.', flush=True)
            return True
        self.pending[joint] = target
        self.arm[joint].publish(Float64(data=math.radians(target - HOME_DEG[joint])))
        print(f'Orden enviada: {joint} = {target:g} grados.', flush=True)
        return True


def main(args=None):
    rclpy.init(args=args)
    node = StationCalibrator()
    print('Ajuste: t 10 | h 90 | c 160 | estado | guardar | salir', flush=True)
    print('Los angulos son ordenes, no mediciones fisicas. Verifica el movimiento.', flush=True)
    try:
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.05)
            if select.select([sys.stdin], [], [], 0.05)[0]:
                line = sys.stdin.readline()
                if not line or not node.execute(line):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
