"""Órdenes de la primera celda; no representa mediciones de los servos."""
import math

HOME_DEG = {'turret': 90.0, 'shoulder': 120.0, 'elbow': 180.0}
CELL1_DEG = {'turret': 10.0, 'shoulder': 90.0, 'elbow': 160.0}
CELL2_DEG = {'turret': 10.0, 'shoulder': 90.0, 'elbow': 160.0}
# 8 s para la pose y estabilización; HOME secuencial añade unos 13 s.
INSPECTION_WAIT_SECONDS = 8.0


def capture_due(now, started, sent, already_attempted, permitted, wait=INSPECTION_WAIT_SECONDS):
    return (permitted and sent and started is not None and not already_attempted
            and now-started >= wait)


def inspection_wait(pose):
    return max(INSPECTION_WAIT_SECONDS, max(abs(pose[j] - HOME_DEG[j]) / 15.0 for j in HOME_DEG) + 1.0)


def cell_offsets(station, poses=None):
    pose = ({1: CELL1_DEG, 2: CELL2_DEG}[station] if poses is None else poses[str(station)])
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

    def __init__(self, pose=None):
        self.index = 0
        self.last_sent = None
        self.steps = tuple((joint, max(duration, abs(pose[joint]-HOME_DEG[joint])/15.0 + 1.0))
                           for joint, duration in self.STEPS) if pose else self.STEPS

    def next_joint(self, now, permitted):
        if not permitted or self.index >= len(self.steps):
            return None
        if self.last_sent is not None and now-self.last_sent < self.steps[self.index-1][1]:
            return None
        joint = self.steps[self.index][0]
        self.index += 1
        self.last_sent = now
        return joint

    def ready(self, now):
        return (self.index == len(self.steps) and self.last_sent is not None
                and now-self.last_sent >= self.steps[-1][1])
