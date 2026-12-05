"""Calibrador interactivo de los tres servos físicos."""

import math

import rclpy
from rclpy.node import Node
from std_msgs.msg import Float64


class ArmCalibrator(Node):
    def __init__(self):
        super().__init__('arm_calibrator')
        self.arm_publishers = {
            't': self.create_publisher(Float64, '/assemblyscout/arm/turret_position', 10),
            'h': self.create_publisher(Float64, '/assemblyscout/arm/shoulder_position', 10),
            'c': self.create_publisher(Float64, '/assemblyscout/arm/elbow_position', 10),
        }
        self.angles = {'t': 90.0, 'h': 120.0, 'c': 180.0}
        self.neutral = {'t': 90.0, 'h': 120.0, 'c': 180.0}

    def set_angle(self, joint, degrees):
        degrees = max(10.0 if joint == 't' else 20.0, min(180.0, float(degrees)))
        message = Float64()
        # El puente físico suma este desplazamiento al neutro de cada articulación.
        message.data = math.radians(degrees - self.neutral[joint])
        self.arm_publishers[joint].publish(message)
        self.angles[joint] = degrees
        names = {'t': 'Torreta', 'h': 'Hombro', 'c': 'Codo'}
        self.get_logger().info(f'{names[joint]} -> {degrees:.1f} grados')


def main(args=None):
    rclpy.init(args=args)
    node = ArmCalibrator()
    print('Calibrador físico del brazo')
    print('Comandos: t <grados>, h <grados>, c <grados>, estado, salir')
    print('Rango: torreta 10 a 180; hombro y codo 20 a 180 grados.')
    try:
        while rclpy.ok():
            try:
                command = input('> ').strip().lower()
            except (EOFError, KeyboardInterrupt):
                break
            if not command:
                continue
            if command in ('salir', 'q', 'quit'):
                break
            if command in ('estado', 's'):
                print('Torreta: {t:.1f} | Hombro: {h:.1f} | Codo: {c:.1f}'.format(**node.angles))
                continue
            parts = command.split()
            if len(parts) != 2 or parts[0] not in node.arm_publishers:
                print('Usa: t 90 | h 105 | c 75 | estado | salir')
                continue
            try:
                node.set_angle(parts[0], float(parts[1]))
                rclpy.spin_once(node, timeout_sec=0.05)
            except ValueError:
                print('El ángulo debe ser un número.')
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
