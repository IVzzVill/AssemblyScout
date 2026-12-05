"""Desvío conservador hacia el lado supervisado; no usa marcha atrás."""
import math


def _angle(a, b):
    return math.atan2(math.sin(a-b), math.cos(a-b))


class PhysicalEvasion:
    def __init__(self):
        self.phase = 'idle'
        self.origin = None
        self.probe_origin = None
        self.started = None
        self.last_progress = None
        self.last_pose = None
        self.clear_since = None
        self.search_started = None
        self.search_index = 0

    @property
    def active(self):
        return self.phase != 'idle'

    def fail(self, reason):
        self.clear_since = None
        self.phase = 'blocked'
        self.reason = reason
        return 0.0, 0.0, reason

    def start(self, now, pose, front, right):
        self.phase = 'scan'
        self.origin = pose
        self.started = self.last_progress = now
        self.last_pose = pose
        # No se asume que el lado no observado ni la parte trasera estén libres.
        if front < .05 or right < .10 or right > 2.0:
            return self.fail('RUTA BLOQUEADA - ESPACIO INSUFICIENTE')
        return 0.0, 0.0, 'OBSTACULO - INICIANDO DESVIO'

    def step(self, now, pose, front, right, line_visible):
        if self.phase == 'blocked':
            transient = self.reason in ('EVASION: OBSTACULO EN DESVIO',
                                        'EVASION: CAMARA O SENSORES SIN DATOS',
                                        'RUTA BLOQUEADA - ESPACIO INSUFICIENTE',
                                        'EVASION: SIN ESPACIO A LA DERECHA',
                                        'EVASION: FRENTE BLOQUEADO',
                                        'EVASION: ESPACIO INSUFICIENTE',
                                        'EVASION: SIN ODOMETRIA',
                                        'EVASION: SENSORES SIN DATOS',
                                        'EVASION EN PAUSA',
                                        'EVASION AGOTADA - RETIRAR OBSTACULO',
                                        'EVASION: GIRO EXCESIVO',
                                        'EVASION: SIN PROGRESO',
                                        'EVASION: CINTA NO VISIBLE',
                                        'EVASION: OBSTACULO CERCANO')
            clear = (transient and pose is not None and all(math.isfinite(v) for v in pose)
                     and all(math.isfinite(v) and .15 <= v <= 2.0 for v in (front, right))
                     and line_visible)
            if not clear:
                self.clear_since = None
                return 0.0, 0.0, self.reason
            self.__init__()
            return 0.0, 0.0, 'EVASION: RUTA RECUPERADA'
        if pose is None or not all(math.isfinite(v) for v in pose):
            return self.fail('EVASION: SIN ODOMETRIA')
        if not all(math.isfinite(v) and v > 0 for v in (front, right)):
            return self.fail('EVASION: SENSORES SIN DATOS')
        if self.phase == 'idle':
            return self.start(now, pose, front, right)
        if now-self.started > 25 or math.hypot(pose[0]-self.origin[0], pose[1]-self.origin[1]) > .30:
            return self.fail('EVASION AGOTADA - RETIRAR OBSTACULO')
        motion = math.hypot(pose[0]-self.last_pose[0], pose[1]-self.last_pose[1])
        rotation = abs(_angle(pose[2], self.last_pose[2]))
        if motion >= .003 or rotation >= .025:
            self.last_progress, self.last_pose = now, pose
        elif now-self.last_progress > 4:
            return self.fail('EVASION: SIN PROGRESO')
        yaw = _angle(pose[2], self.origin[2])
        if abs(yaw) > .75:
            return self.fail('EVASION: GIRO EXCESIVO')
        if self.phase == 'scan':
            if front < .05 or right < .085 or yaw > .10:
                return self.fail('EVASION: SIN ESPACIO A LA DERECHA')
            if front >= .10 and .10 <= right <= 2.0 and yaw <= -.20:
                self.phase = 'probe'
                self.probe_origin = pose
                self.last_progress = now
                return 0.0, 0.0, 'DESVIO: CAMINO FRONTAL LIBRE'
            if yaw <= -.60:
                return self.fail('EVASION: FRENTE BLOQUEADO')
            return 0.0, -.18, 'EVASION: GIRANDO A LA DERECHA'
        if self.phase == 'probe':
            if front < .09 or right < .075 or right > 2.0:
                return self.fail('EVASION: OBSTACULO EN DESVIO')
            traveled = math.hypot(pose[0]-self.probe_origin[0], pose[1]-self.probe_origin[1])
            if traveled >= .12:
                self.phase = 'restore'
                self.last_progress = now
                return 0.0, 0.0, 'DESVIO: BUSCANDO ORIENTACION DE RUTA'
            return .025, 0.0, 'EVASION: AVANZANDO LENTO'
        if self.phase == 'restore':
            if front < .10 or right < .10 or right > 2.0:
                return self.fail('EVASION: ESPACIO INSUFICIENTE')
            if yaw >= -.04:
                self.phase = 'reacquire'
                self.search_started = now
                self.last_progress = now
                return 0.0, 0.0, 'EVASION: BUSCANDO CINTA'
            return 0.0, .18, 'EVASION: RECUPERANDO ORIENTACION'
        if self.phase == 'reacquire':
            if front < .10 or right < .10 or right > 2.0:
                return self.fail('EVASION: OBSTACULO CERCANO')
            if line_visible:
                self.phase = 'idle'
                return 0.0, 0.0, 'EVASION COMPLETA - RUTA RECUPERADA'
            if now-self.search_started > 8:
                return self.fail('EVASION: CINTA NO VISIBLE')
            targets = (.25, -.25, 0.0)
            error = targets[self.search_index] - yaw
            if abs(error) < .035:
                self.search_index += 1
                if self.search_index == len(targets):
                    return self.fail('EVASION: CINTA NO VISIBLE')
                error = targets[self.search_index] - yaw
            return 0.0, max(-.18, min(.18, error)), 'EVASION: BUSCANDO CINTA'
        return self.fail('EVASION: ESTADO INVALIDO')
