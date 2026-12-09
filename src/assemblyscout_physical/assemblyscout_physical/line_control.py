"""Control de prueba física; reloj monotónico y parada ante datos ausentes."""
import math


class LineControl:
    def __init__(self, speed=0.037, delays=(1.5, 3.0), dwell=7.0, distances=(0.12, 0.12), turn_direction=-1, final_delay=18.0, require_marker_odom=False):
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
        self.search_anchor = None
        self.search_attempts = 0
        self.next_search_time = 0.0
        self.last_turn = 0.0
        self.filtered_offset = self.filtered_heading = None
        self.line_missing_since = None
        self.marker_pose = None
        self.marker_accepted_pose = None
        self.cross_time = 0.0
        self.cross_origin = None
        self.cross_failed = False
        self.cross_reason = ''
        self.blind_since = None
        self.blind_origin = None
        self.turn_start = None
        self.turn_time = None
        self.turn_failed = False
        self.turn_recoverable = False
        self.final_stop_since = None
        self.final_locked_yaw = None
        self.marker_alignment_origin = None
        self.marker_alignment_started = None

    def recover(self, now, pose, search_clear=True):
        # Hasta dos abanicos alrededor del mismo origen, sin avanzar.
        if not search_clear:
            self.search = None
            return 0.0, 0.0, 'BUSQUEDA EN ESPERA: SENSORES'
        if pose is None or not all(math.isfinite(v) for v in pose):
            self.search = None
            return 0.0, 0.0, 'SIN ORIENTACION - DETENIDO'
        if self.search is None:
            if self.search_attempts >= 2:
                return 0.0, 0.0, 'SIN RUTA TRAS BUSQUEDA - DETENIDO'
            if now < self.next_search_time:
                return 0.0, 0.0, 'BUSQUEDA: ESPERANDO SIGUIENTE INTENTO'
            if self.search_anchor is None:
                self.search_anchor = pose
            self.search_ready = False
            self.search_attempts += 1
            direction = 1 if self.last_turn >= 0 else -1
            if self.search_attempts == 2:
                direction = -direction
            self.search = [now, self.search_anchor, direction, 0]
        start, origin, direction, phase = self.search
        yaw = math.atan2(math.sin(pose[2]-origin[2]), math.cos(pose[2]-origin[2]))
        if now-start >= 10.0 or math.hypot(pose[0]-origin[0], pose[1]-origin[1]) > 0.03 or abs(yaw) > 0.40:
            self.search = None
            self.next_search_time = now + 1.0
            return 0.0, 0.0, 'BUSQUEDA AGOTADA - DETENIDO'
        targets = (direction * 0.30, -direction * 0.30, 0.0)
        error = targets[phase]-yaw
        if abs(error) < 0.025:
            phase += 1
            if phase == 3:
                self.search = None
                self.next_search_time = now + 1.0
                return 0.0, 0.0, 'SIN RUTA TRAS ABANICO - DETENIDO'
            self.search[3] = phase
            error = targets[phase]-yaw
        return 0.0, max(-0.16, min(0.16, 2.0*error)), 'BUSCANDO CINTA EN ABANICO'

    def reset_tracking(self):
        self.filtered_offset = self.filtered_heading = None
        self.last_turn = 0.0
        self.line_missing_since = None
        self.visible_time = 0.0
        self.search_ready = False
        self.search = None
        self.search_anchor = None
        self.search_attempts = 0
        self.next_search_time = 0.0

    def restart_after_finish(self, pose):
        """Nueva vuelta sin volver a contar la marca que queda bajo el robot."""
        if self.phase != 'fin':
            return False
        if self.require_marker_odom and (pose is None or not all(math.isfinite(v) for v in pose)):
            return False
        self.reset()
        if self.require_marker_odom:
            self.marker_ready = False
            self.marker_accepted_pose = pose
        return True

    def resume_station(self):
        if self.phase != 'parada':
            return False
        self.phase = 'ruta'
        self.elapsed = 0.0
        self.reset_tracking()
        self.search_ready = True
        return True

    def resume_image_interruption(self):
        if not self.cross_failed or self.cross_reason != 'SIN IMAGEN':
            return False
        self.cross_failed = False
        self.cross_reason = ''
        self.cross_origin = None
        self.was_moving = False
        return True

    def recover_telemetry_interruption(self, image_fresh, pose, safety_clear):
        if (not self.cross_failed or self.cross_reason not in ('SIN IMAGEN', 'SIN ODOMETRIA')
                or not image_fresh or not safety_clear or pose is None
                or not all(math.isfinite(v) for v in pose)):
            return False
        self.cross_failed = False
        self.cross_reason = ''
        self.cross_origin = None
        self.was_moving = False
        return True

    def step(self, now, reading, fresh, enabled, obstacle=False, pose=None, allow_obstacle_resume=False,
             search_clear=True, base_stopped=None):
        dt = 0.0 if self.last_time is None else max(0.0, min(0.2, now-self.last_time))
        self.last_time = now
        previous_motion = self.was_moving
        self.was_moving = False
        if fresh:
            self.blind_since = None
            self.blind_origin = None
        if (self.phase == 'conteo' and not fresh and enabled and not obstacle and not self.cross_failed
                and self.require_marker_odom and self.marker_accepted_pose is not None
                and pose is not None and all(math.isfinite(v) for v in pose)):
            if self.blind_since is None:
                self.blind_since = now
                self.blind_origin = pose
            x0, y0, yaw0 = self.marker_accepted_pose
            traveled = math.hypot(pose[0]-self.blind_origin[0], pose[1]-self.blind_origin[1])
            total = math.hypot(pose[0]-x0, pose[1]-y0)
            limit = self.distances[self.station-1] if self.station in (1, 2) else .02*self.final_delay+.05
            if traveled < .10 and total < limit and 0 <= now-self.blind_since < 3.0:
                if previous_motion:
                    self.elapsed += dt
                if self.station in (1, 2) and self.elapsed >= self.delays[self.station-1]:
                    self.phase = 'parada'
                    return 0.0, 0.0, f'PARADA CELDA {self.station}'
                if self.station == 3 and self.elapsed >= self.final_delay:
                    self.phase = 'giro_final'
                    return 0.0, 0.0, 'TERCERA MARCA - DETENIDO'
                yaw_error = math.atan2(math.sin(yaw0-pose[2]), math.cos(yaw0-pose[2]))
                self.was_moving = True
                return min(self.speed, .02), max(-.12, min(.12, yaw_error)), 'MARCA: AVANCE CON ODOMETRIA'
        if not enabled or obstacle or not fresh:
            self.final_stop_since = None
            if self.phase == 'giro_final' and self.turn_start is not None:
                self.turn_failed = True
                self.turn_recoverable = True
            if self.phase == 'conteo':
                self.cross_failed = True
                self.cross_reason = ('PAUSA' if not enabled else
                                     str(obstacle) if obstacle and isinstance(obstacle, str) else
                                     'OBSTACULO / SENSORES' if obstacle else 'SIN IMAGEN')
            self.red_time = self.clear_time = self.visible_time = 0.0
            self.reset_tracking()
            return 0.0, 0.0, ('PAUSA' if not enabled else 'OBSTACULO / SENSORES' if obstacle else 'SIN IMAGEN')
        if self.phase == 'fin':
            return 0.0, 0.0, 'RECORRIDO TERMINADO - ESPACIO PARA OTRA VUELTA'
        if self.phase == 'giro_final':
            if pose is None or not all(math.isfinite(v) for v in pose):
                self.turn_failed = True
                self.turn_recoverable = True
                self.final_stop_since = None
                return 0.0, 0.0, 'GIRO EN ESPERA: SIN ODOMETRIA'
            if self.turn_failed:
                if self.turn_recoverable and allow_obstacle_resume:
                    self.turn_failed = self.turn_recoverable = False
                    self.turn_time = now
                    return 0.0, 0.0, 'GIRO: REANUDANDO'
                return 0.0, 0.0, 'GIRO EN ESPERA'
            if self.turn_start is None:
                if base_stopped is not None:
                    if not base_stopped:
                        self.final_stop_since = None
                        return 0.0, 0.0, 'TERCERA MARCA: ESPERANDO PARADA'
                    if self.final_stop_since is None:
                        self.final_stop_since = now
                    if now-self.final_stop_since < .4:
                        return 0.0, 0.0, 'TERCERA MARCA: ESPERANDO PARADA'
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
                self.turn_recoverable = False
                return 0.0, 0.0, 'GIRO INTERRUMPIDO - REVISAR ODOMETRIA'
            return 0.0, self.turn_direction * 0.22, 'GIRANDO 90 GRADOS'
        if self.cross_failed:
            route_ok = (reading.get('ruta_negra') and reading.get('confianza_ruta', 0) >= .6
                        and reading.get('franja_cercana') == 0)
            if (allow_obstacle_resume and self.cross_reason in
                    ('OBSTACULO FRENTE', 'OBSTACULO DERECHA', 'OBSTACULO / SENSORES',
                     'SENSORES SIN DATOS', 'SIN IMAGEN', 'SIN ODOMETRIA', 'PAUSA', 'CINTA PERDIDA')
                    and (self.cross_reason != 'CINTA PERDIDA' or route_ok)
                    and pose is not None and all(math.isfinite(v) for v in pose)):
                self.cross_failed = False
                self.cross_reason = ''
                self.cross_origin = None
                self.was_moving = False
            else:
                return 0.0, 0.0, f'CRUCE EN ESPERA: {self.cross_reason}'
        if self.phase == 'parada':
            return 0.0, 0.0, f'PARADA CELDA {self.station} - ESPACIO PARA CONTINUAR'
        red = reading.get('marca_estacion_roja', False)
        if self.marker_alignment_origin is not None:
            origin = self.marker_alignment_origin
            if pose is None or not all(math.isfinite(v) for v in pose):
                return 0.0, 0.0, 'MARCA FINAL: ESPERANDO ODOMETRIA'
            if math.hypot(pose[0]-origin[0], pose[1]-origin[1]) > .03:
                return 0.0, 0.0, 'MARCA FINAL: REVISAR POSICION'
            yaw_error = math.atan2(math.sin(pose[2]-origin[2]), math.cos(pose[2]-origin[2]))
            if now-self.marker_alignment_started > 8 or abs(yaw_error) > .40:
                return 0.0, 0.0, 'MARCA FINAL: ALINEACION INTERRUMPIDA'
            if abs(yaw_error) > .04:
                return 0.0, max(-.12, min(.12, -1.5*yaw_error)), 'MARCA FINAL: ALINEANDO TRAS BUSQUEDA'
            self.marker_alignment_origin = None
            self.marker_alignment_started = None
            self.search = None
            red = True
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
            if self.station == 2 and self.search is not None and pose is not None:
                origin = self.search[1]
                yaw_error = math.atan2(math.sin(pose[2]-origin[2]), math.cos(pose[2]-origin[2]))
                if abs(yaw_error) > .04:
                    self.marker_alignment_origin = origin
                    self.marker_alignment_started = now
                    return 0.0, 0.0, 'MARCA FINAL: ALINEANDO TRAS BUSQUEDA'
            self.marker_accepted_pose = pose
            self.station += 1
            self.marker_ready = False
            if self.station == 3:
                self.final_locked_yaw = None
            if self.station in (1, 2, 3):
                self.phase = 'conteo'
                self.elapsed = 0.0
                self.cross_origin = None
        if self.phase == 'ruta' and self.station < 2 and self.marker_ready and reading.get('marca_candidata') and not red:
            return 0.0, 0.0, 'MARCA CANDIDATA - ESPERANDO CONFIRMACION'
        valid = (reading.get('ruta_negra') and reading.get('confianza_ruta', 0) >= 0.6
                 and reading.get('franja_cercana') == 0)
        values = (reading.get('desviacion'), reading.get('angulo_linea'))
        valid = valid and all(isinstance(v, (int, float)) and math.isfinite(v) for v in values)
        if self.phase == 'conteo':
            if previous_motion:
                self.elapsed += dt
            if self.station == 3 and self.require_marker_odom:
                if (pose is None or self.marker_accepted_pose is None
                        or not all(math.isfinite(v) for v in pose)):
                    self.cross_failed = True
                    self.cross_reason = 'SIN ODOMETRIA'
                    return 0.0, 0.0, 'MARCA FINAL: SIN ODOMETRIA - DETENIDO'
                max_final_distance = round(.02 * self.final_delay + .05, 6)
                if math.hypot(pose[0]-self.marker_accepted_pose[0],
                              pose[1]-self.marker_accepted_pose[1]) >= max_final_distance:
                    self.phase = 'giro_final'
                    return 0.0, 0.0, 'MARCA FINAL: LIMITE DE AVANCE - INICIAR GIRO'
            remaining = max(0.0, (self.final_delay if self.station == 3 else self.delays[self.station - 1]) - self.elapsed)
            if remaining <= 0.0:
                if self.station == 3:
                    self.phase = 'giro_final'
                    return 0.0, 0.0, 'TERCERA MARCA - DETENIDO'
                self.phase = 'parada'
                return 0.0, 0.0, f'PARADA CELDA {self.station} - ESPACIO PARA CONTINUAR'
            if self.station == 3 and self.elapsed >= 5.0:
                # Mantener el rumbo alcanzado, no un giro constante, para no
                # seguir una nueva curva ni describir círculos durante 13 s.
                if self.final_locked_yaw is None and pose is not None:
                    self.final_locked_yaw = pose[2]
                error = (0.0 if self.final_locked_yaw is None or pose is None else
                         math.atan2(math.sin(self.final_locked_yaw-pose[2]),
                                    math.cos(self.final_locked_yaw-pose[2])))
                self.was_moving = True
                return min(self.speed, 0.02), max(-.12, min(.12, error)), f'MARCA FINAL: RUMBO FIJO {remaining:.1f} s'
            if not valid:
                if self.station == 3:
                    self.was_moving = True
                    return min(self.speed, 0.02), 0.0, f'MARCA FINAL: buscar cinta {remaining:.1f} s'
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
            self.red_time = 0.0
            self.visible_time = 0.0
            if self.line_missing_since is None:
                self.line_missing_since = now
            if self.search is None and now-self.line_missing_since < .4:
                return 0.0, 0.0, 'ESPERANDO CINTA - DETENIDO'
            self.filtered_offset = self.filtered_heading = None
            return self.recover(now, pose, search_clear)
        self.search = None
        self.search_anchor = None
        self.search_attempts = 0
        self.next_search_time = 0.0
        self.line_missing_since = None
        self.visible_time += dt
        if self.visible_time >= 0.3:
            self.search_ready = True
        offset, heading = values
        # Limita la intensidad y el ritmo del giro a velocidades altas.
        scale = min(0.55, self.speed / .04)
        target = scale * max(-0.30, min(0.30, -0.40 * offset - 0.30 * heading))
        change = 0.60 * scale * (dt if dt > 0 else 0.05)
        angular = self.last_turn + max(-change, min(change, target-self.last_turn))
        self.last_turn = angular
        # Una velocidad demasiado baja puede no vencer la fricción de las
        # ruedas. El mínimo se escala con la velocidad elegida por el usuario.
        linear = max(min(.020, self.speed),
                     self.speed * max(0.65, 1.0 - 0.65*abs(heading) - 0.5*abs(offset)))
        if self.phase == 'ruta' and self.station == 2 and reading.get('marca_candidata'):
            linear = min(linear, .026)
        self.was_moving = linear > 0
        label = 'SIGUIENDO AZUL'
        if self.phase == 'conteo':
            linear = min(linear, 0.02)
            label = f'MARCA {self.station}: parar en {remaining:.1f} s'
        return linear, angular, label
