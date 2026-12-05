"""Órdenes de la primera celda; no representa mediciones de los servos."""
import math

HOME_DEG = {'turret': 90.0, 'shoulder': 120.0, 'elbow': 180.0}
CELL1_DEG = {'turret': 10.0, 'shoulder': 90.0, 'elbow': 160.0}
CELL2_DEG = {'turret': 10.0, 'shoulder': 90.0, 'elbow': 160.0}
# 8 s para la pose y estabilización; HOME secuencial añade unos 13 s.
INSPECTION_WAIT_SECONDS = 8.0


def capture_due(now, started, sent, already_attempted, permitted):
    return (permitted and sent and started is not None and not already_attempted
            and now-started >= INSPECTION_WAIT_SECONDS)


def cell_offsets(station):
    pose = {1: CELL1_DEG, 2: CELL2_DEG}[station]
    return {joint: math.radians(angle - HOME_DEG[joint])
            for joint, angle in pose.items()}


def cell1_offsets():
    return cell_offsets(1)


class StationArm:
    def __init__(self):
        self.sent = False

    def should_send(self, drive, enabled, phase, station, blocked, fresh, connected):
        return (not self.sent and drive and enabled and phase == 'parada'
                and station in (1, 2) and not blocked and fresh and connected)


class HomeSequence:
    """Intervalos conservadores; los tiempos no miden la posición física."""
    STEPS = (('turret', 7.0), ('shoulder', 3.0), ('elbow', 3.0))

    def __init__(self):
        self.index = 0
        self.last_sent = None

    def next_joint(self, now, permitted):
        if not permitted or self.index >= len(self.STEPS):
            return None
        if self.last_sent is not None and now-self.last_sent < self.STEPS[self.index-1][1]:
            return None
        joint = self.STEPS[self.index][0]
        self.index += 1
        self.last_sent = now
        return joint

    def ready(self, now):
        return (self.index == len(self.STEPS) and self.last_sent is not None
                and now-self.last_sent >= self.STEPS[-1][1])
