"""Control de prueba física; reloj monotónico y parada ante datos ausentes."""
import math


class LineControl:
    def __init__(self, speed=0.04, delays=(5.0, 3.0), dwell=7.0):
        self.speed = speed
        self.delays = delays
        self.dwell = dwell
        self.reset()

    def reset(self):
        self.station = 0
        self.phase = 'ruta'
        self.elapsed = 0.0
        self.red_time = 0.0
        self.clear_time = 0.0
        self.marker_ready = True
        self.last_time = None
        self.was_moving = False
        self.visible_time = 0.0
        self.search_ready = False
        self.search = None
        self.last_turn = 0.0

    def recover(self, now, pose):
        # Un solo abanico, medido desde la orientación de inicio; nunca avanza.
        if pose is None or not all(math.isfinite(v) for v in pose):
            self.search_ready = False
            self.search = None
            return 0.0, 0.0, 'SIN ORIENTACION - DETENIDO'
        if self.search is None:
            if not self.search_ready:
                return 0.0, 0.0, 'SIN CINTA - DETENIDO'
            self.search_ready = False
            self.search = [now, pose, 1 if self.last_turn >= 0 else -1, 0]
        start, origin, direction, phase = self.search
        yaw = math.atan2(math.sin(pose[2]-origin[2]), math.cos(pose[2]-origin[2]))
        if now-start >= 8.0 or math.hypot(pose[0]-origin[0], pose[1]-origin[1]) > 0.03 or abs(yaw) > 0.40:
            self.search = None
            return 0.0, 0.0, 'BUSQUEDA AGOTADA - DETENIDO'
        targets = (direction * 0.30, -direction * 0.30, 0.0)
        error = targets[phase]-yaw
        if abs(error) < 0.025:
            phase += 1
            if phase == 3:
                self.search = None
                return 0.0, 0.0, 'SIN RUTA TRAS ABANICO - DETENIDO'
            self.search[3] = phase
            error = targets[phase]-yaw
        return 0.0, max(-0.20, min(0.20, 2.0*error)), 'BUSCANDO CINTA EN ABANICO'

    def step(self, now, reading, fresh, enabled, obstacle=False, pose=None):
        dt = 0.0 if self.last_time is None else max(0.0, min(0.2, now-self.last_time))
        self.last_time = now
        previous_motion = self.was_moving
        self.was_moving = False
        if not enabled or obstacle or not fresh:
            self.red_time = self.clear_time = self.visible_time = 0.0
            self.search = None
            self.search_ready = False
            self.last_turn = 0.0
            return 0.0, 0.0, ('PAUSA' if not enabled else 'OBSTACULO / SENSORES' if obstacle else 'SIN IMAGEN')
        if self.phase == 'fin':
            return 0.0, 0.0, 'RECORRIDO TERMINADO - R para reiniciar'
        if self.phase == 'parada':
            self.elapsed += dt
            if self.elapsed >= self.dwell:
                self.phase = 'fin' if self.station == len(self.delays) else 'ruta'
                self.elapsed = 0.0
            return 0.0, 0.0, f'PARADA CELDA {self.station} ({self.elapsed:.1f}s)'
        valid = (reading.get('ruta_negra') and reading.get('confianza_ruta', 0) >= 0.6
                 and reading.get('franja_cercana') == 0)
        values = (reading.get('desviacion'), reading.get('angulo_linea'))
        if not valid or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
            self.red_time = self.clear_time = 0.0
            self.visible_time = 0.0
            return self.recover(now, pose)
        self.search = None
        self.visible_time += dt
        if self.visible_time >= 0.3:
            self.search_ready = True
        red = reading.get('marca_estacion_roja', False)
        self.red_time = self.red_time + dt if red else 0.0
        self.clear_time = self.clear_time + dt if not red else 0.0
        if not self.marker_ready and self.clear_time >= 1.0:
            self.marker_ready = True
        if self.phase == 'ruta' and self.marker_ready and self.red_time >= 0.2:
            self.station += 1
            self.phase = 'conteo'
            self.marker_ready = False
            self.elapsed = 0.0
        if self.phase == 'conteo':
            if previous_motion:
                self.elapsed += dt
            if self.elapsed >= self.delays[self.station-1]:
                self.phase = 'parada'
                self.elapsed = 0.0
                return 0.0, 0.0, f'PARADA CELDA {self.station}'
        offset, heading = values
        # Menos centrado agresivo sobre un punto adelantado; anticipar la curva.
        target = max(-0.30, min(0.30, -0.40 * offset - 0.30 * heading))
        change = 0.60 * (dt if dt > 0 else 0.05)
        angular = self.last_turn + max(-change, min(change, target-self.last_turn))
        self.last_turn = angular
        linear = self.speed * max(0.35, 1.0 - 0.65*abs(heading) - 0.5*abs(offset))
        self.was_moving = linear > 0
        label = 'SIGUIENDO AZUL'
        if self.phase == 'conteo':
            label = f'CELDA {self.station}: parar en {max(0, self.delays[self.station-1]-self.elapsed):.1f}s'
        return linear, angular, label
