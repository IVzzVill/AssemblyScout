"""Control de prueba física; reloj monotónico y parada ante datos ausentes."""
import math


class LineControl:
    def __init__(self, speed=0.04, delays=(3.0, 3.0), dwell=7.0, distances=(0.12, 0.12), turn_direction=-1, final_delay=5.0, require_marker_odom=False):
        self.speed = speed
        self.delays = delays
        self.dwell = dwell
        self.distances = distances
        self.turn_direction = turn_direction
        self.final_delay = final_delay
        self.require_marker_odom = require_marker_odom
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
        self.marker_pose = None
        self.marker_accepted_pose = None
        self.cross_time = 0.0
        self.cross_origin = None
        self.cross_failed = False
        self.cross_reason = ''
        self.turn_start = None
        self.turn_time = None
        self.turn_failed = False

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

    def resume_station(self):
        if self.phase != 'parada':
            return False
        self.phase = 'ruta'
        self.elapsed = 0.0
        return True

    def resume_image_interruption(self):
        if not self.cross_failed or self.cross_reason != 'SIN IMAGEN':
            return False
        self.cross_failed = False
        self.cross_reason = ''
        self.cross_origin = None
        self.was_moving = False
        return True

    def step(self, now, reading, fresh, enabled, obstacle=False, pose=None):
        dt = 0.0 if self.last_time is None else max(0.0, min(0.2, now-self.last_time))
        self.last_time = now
        previous_motion = self.was_moving
        self.was_moving = False
        if not enabled or obstacle or not fresh:
            if self.phase == 'giro_final' and self.turn_start is not None:
                self.turn_failed = True
            if self.phase == 'conteo':
                self.cross_failed = True
                self.cross_reason = ('PAUSA' if not enabled else
                                     str(obstacle) if obstacle and isinstance(obstacle, str) else
                                     'OBSTACULO / SENSORES' if obstacle else 'SIN IMAGEN')
            self.red_time = self.clear_time = self.visible_time = 0.0
            self.search = None
            self.search_ready = False
            self.last_turn = 0.0
            return 0.0, 0.0, ('PAUSA' if not enabled else 'OBSTACULO / SENSORES' if obstacle else 'SIN IMAGEN')
        if self.phase == 'fin':
            return 0.0, 0.0, 'RECORRIDO TERMINADO - R para reiniciar'
        if self.phase == 'giro_final':
            if self.turn_failed or pose is None or not all(math.isfinite(v) for v in pose):
                self.turn_failed = True
                return 0.0, 0.0, 'GIRO INTERRUMPIDO - R para reiniciar'
            if self.turn_start is None:
                self.turn_start = pose
                self.turn_time = now
                return 0.0, 0.0, 'INICIANDO GIRO FINAL'
            x, y, yaw = self.turn_start
            angle = math.atan2(math.sin(pose[2]-yaw), math.cos(pose[2]-yaw))*self.turn_direction
            if angle >= math.pi/2 - 0.035:
                self.phase = 'fin'
                return 0.0, 0.0, 'GIRO FINAL COMPLETADO'
            if angle < -0.10 or now-self.turn_time > 20 or math.hypot(pose[0]-x, pose[1]-y) > .08:
                self.turn_failed = True
                return 0.0, 0.0, 'GIRO INTERRUMPIDO - R para reiniciar'
            return 0.0, self.turn_direction * 0.22, 'GIRANDO 90 GRADOS'
        if self.cross_failed:
            action = 'ESPACIO' if self.cross_reason == 'SIN IMAGEN' else 'R para reiniciar'
            return 0.0, 0.0, f'CRUCE: {self.cross_reason} - {action}'
        if self.phase == 'parada':
            return 0.0, 0.0, f'PARADA CELDA {self.station} - ESPACIO PARA CONTINUAR'
        red = reading.get('marca_estacion_roja', False)
        self.clear_time = self.clear_time + dt if not red else 0.0
        marker_distance_ok = (not self.require_marker_odom or
                              (self.marker_accepted_pose is not None and pose is not None
                               and all(math.isfinite(v) for v in pose)
                               and math.hypot(pose[0]-self.marker_accepted_pose[0],
                                              pose[1]-self.marker_accepted_pose[1]) >= .12))
        if self.phase == 'ruta' and not self.marker_ready and self.clear_time >= 1.0 and marker_distance_ok:
            self.marker_ready = True
        if self.phase == 'ruta' and self.marker_ready and red:
            if self.require_marker_odom and (pose is None or not all(math.isfinite(v) for v in pose)):
                return 0.0, 0.0, 'MARCA: SIN ODOMETRIA - DETENIDO'
            self.marker_accepted_pose = pose
            self.station += 1
            self.marker_ready = False
            if self.station in (1, 3):
                self.phase = 'conteo'
                self.elapsed = 0.0
                self.cross_origin = None
            elif self.station == 2:
                self.phase = 'parada'
                return 0.0, 0.0, f'PARADA CELDA {self.station} - ESPACIO PARA CONTINUAR'
        valid = (reading.get('ruta_negra') and reading.get('confianza_ruta', 0) >= 0.6
                 and reading.get('franja_cercana') == 0)
        values = (reading.get('desviacion'), reading.get('angulo_linea'))
        if self.phase == 'conteo':
            if previous_motion:
                self.elapsed += dt
            remaining = max(0.0, (self.final_delay if self.station == 3 else self.delays[0]) - self.elapsed)
            if remaining <= 0.0:
                if self.station == 3:
                    self.phase = 'giro_final'
                    return 0.0, 0.0, 'TERCERA MARCA - DETENIDO'
                self.phase = 'parada'
                return 0.0, 0.0, f'PARADA CELDA {self.station} - ESPACIO PARA CONTINUAR'
            if not valid:
                if self.station == 3:
                    if self.require_marker_odom:
                        if (pose is None or self.marker_accepted_pose is None
                                or not all(math.isfinite(v) for v in pose)):
                            self.cross_failed = True
                            self.cross_reason = 'SIN ODOMETRIA'
                            return 0.0, 0.0, 'MARCA FINAL: SIN ODOMETRIA - DETENIDO'
                        if math.hypot(pose[0]-self.marker_accepted_pose[0],
                                      pose[1]-self.marker_accepted_pose[1]) > .15:
                            self.cross_failed = True
                            self.cross_reason = 'DISTANCIA EXCEDIDA'
                            return 0.0, 0.0, 'MARCA FINAL: DISTANCIA EXCEDIDA - DETENIDO'
                    self.was_moving = True
                    return min(self.speed, 0.02), 0.0, f'MARCA FINAL: parar en {remaining:.1f} s'
                if self.cross_origin is None:
                    self.cross_origin = now
                if now-self.cross_origin > 2.0:
                    self.cross_failed = True
                    self.cross_reason = 'CINTA PERDIDA'
                    return 0.0, 0.0, 'CINTA PERDIDA - DETENIDO'
                self.was_moving = True
                return min(self.speed, 0.02), 0.0, f'MARCA {self.station}: parar en {remaining:.1f} s'
            self.cross_origin = None
        if not valid or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
            self.red_time = self.clear_time = 0.0
            self.visible_time = 0.0
            return self.recover(now, pose)
        self.search = None
        self.visible_time += dt
        if self.visible_time >= 0.3:
            self.search_ready = True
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
            linear = min(linear, 0.02)
            label = f'MARCA {self.station}: parar en {remaining:.1f} s'
        return linear, angular, label
