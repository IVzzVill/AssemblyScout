"""Detector de barras de estación para cámara física, independiente de Gazebo."""
import cv2
import numpy as np
from collections import deque
import time


def detect_marker(frame, final=False):
    height, width = frame.shape[:2]
    top, bottom = int(height * .48), int(height * .92)
    roi = frame[top:bottom]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    red = cv2.bitwise_or(cv2.inRange(hsv, (0, 155, 100), (10, 255, 255)),
                         cv2.inRange(hsv, (170, 155, 100), (179, 255, 255)))
    red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=2)
    blue = cv2.inRange(hsv, (95, 100, 55), (130, 255, 255))
    contours, _ = cv2.findContours(red, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    accepted = None
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        minimum_depth = .15 if final else .50
        if (cv2.contourArea(contour) < 160 or h < 6 or w < width*.10 or w < 2.5*h
                or y+h < roi.shape[0]*minimum_depth):
            continue
        # La cinta azul debe encontrarse junto a la barra y cruzar su zona
        # interior, incluso si el rojo tapa el tramo de azul justo debajo.
        # En la marca final la barra aparece más lejos. Se necesita una
        # porción mayor de cinta para estimar bien su dirección, especialmente
        # cuando la cinta es más ancha que la franja cercana disponible.
        margin = max(12, int(roi.shape[0]*(.30 if final else .15)))
        x1, x2 = x+int(w*.08), x+w-int(w*.08)
        nearby = blue[max(0, y-margin):min(roi.shape[0], y+h+margin), x1:x2]
        if nearby.size and cv2.countNonZero(nearby) >= 80:
            points = cv2.findNonZero(nearby)
            vx, vy, px, py = (float(v) for v in cv2.fitLine(points, cv2.DIST_L2, 0, .01, .01).flatten())
            if abs(vy) < .5*abs(vx) or abs(vy) < .01:
                continue
            projected_x = x1 + px + (y+h/2 - max(0, y-margin) - py)*vx/vy
            if x+w*.08 <= projected_x <= x+w*.92:
                accepted = (x, top+y, w, h)
                break
    return accepted


class MarkerConfirmation:
    """Dos candidatos en tres cuadros recientes; exige candidato actual."""
    def __init__(self, window_seconds=.30):
        self.window_seconds = window_seconds
        self.recent = deque(maxlen=3)

    def update(self, detected, now=None):
        now = time.monotonic() if now is None else now
        if self.recent and (now < self.recent[-1][0] or now-self.recent[-1][0] > self.window_seconds):
            self.recent.clear()
        self.recent.append((now, bool(detected)))
        return bool(detected) and sum(flag for stamp, flag in self.recent
                                      if 0 <= now-stamp <= self.window_seconds) >= 2
