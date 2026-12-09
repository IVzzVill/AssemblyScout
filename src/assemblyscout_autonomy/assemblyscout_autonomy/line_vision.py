"""Seguimiento robusto de cinta azul desde la cámara fija del chasis.

La Yuji no participa: esta fuente sólo consume
``/assemblyscout/base/camera/image``.  El detector mide la cinta en varias
franjas del suelo, por lo que entrega tanto el centro lateral como la dirección
de la curva que hay delante del robot.
"""

import json

import cv2
import numpy as np
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_msgs.msg import String

ROUTE_BLUE_LOW = np.array((95, 100, 55))
ROUTE_BLUE_HIGH = np.array((130, 255, 255))
MIN_ROUTE_AREA = 90
MIN_STATION_BLUE_PIXELS = 350
MIN_STATION_RED_AREA = 70

STATION_RED_LOW_1 = np.array((0, 110, 65))
STATION_RED_HIGH_1 = np.array((12, 255, 255))
STATION_RED_LOW_2 = np.array((165, 110, 65))
STATION_RED_HIGH_2 = np.array((179, 255, 255))

# Bandas relativas dentro del ROI de piso, de la más cercana a la más lejana.
# La cinta debe aparecer en dos de ellas para controlar la base con confianza.
TRACK_BANDS = ((0.68, 0.96), (0.40, 0.65), (0.14, 0.37))


def _blue_route_mask(roi):
    """Segmenta cinta azul saturada y descarta las sombras del robot."""
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(hsv, ROUTE_BLUE_LOW, ROUTE_BLUE_HIGH)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    blue = cv2.morphologyEx(blue, cv2.MORPH_OPEN, kernel)
    blue = cv2.morphologyEx(blue, cv2.MORPH_CLOSE, kernel, iterations=2)
    return hsv, blue


def _station_red_mask(roi):
    """Segmenta una barra roja de estación sin confundirla con la ruta azul."""
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    lower_red = cv2.inRange(hsv, STATION_RED_LOW_1, STATION_RED_HIGH_1)
    upper_red = cv2.inRange(hsv, STATION_RED_LOW_2, STATION_RED_HIGH_2)
    red = cv2.bitwise_or(lower_red, upper_red)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    return cv2.morphologyEx(red, cv2.MORPH_CLOSE, kernel, iterations=2)


def _has_station_red(mask):
    """Activa una estación sólo cuando la barra ya llegó a la franja cercana.

    Ver una barra roja a distancia es normal: todavía falta recorrer cinta azul.
    La misma franja inferior que guía al chasis es la que autoriza el conteo de
    estación, de modo que el evento ocurre sólo al llegar a ella.
    """
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    near_top = int(mask.shape[0] * TRACK_BANDS[0][0])
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] < MIN_STATION_RED_AREA:
            continue
        component = labels == label
        if np.count_nonzero(component[near_top:, :]) >= MIN_STATION_RED_AREA:
            return True
    return False


def _select_route_component(mask):
    """Escoge la cinta que toca la franja cercana, no un objeto negro lejano."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    height, width = mask.shape
    near_top = int(height * TRACK_BANDS[0][0])
    best = None
    for label in range(1, count):
        x, y, component_width, component_height, area = stats[label]
        # Con la cámara baja e inclinada la cinta cercana puede ocupar una
        # porción grande del encuadre. El límite anterior (22 %) la rechazaba
        # justo cuando estaba debajo del chasis. Aún se excluyen imágenes casi
        # por completo negras, que no pueden ser una franja de cinta útil.
        if area < MIN_ROUTE_AREA or area > height * width * 0.65:
            continue
        component = labels == label
        near_pixels = int(np.count_nonzero(component[near_top:, :]))
        # Una ruta que todavía no llega a la franja cercana se conserva como
        # posible, pero no gana frente a cinta directamente bajo el chasis.
        score = near_pixels * 5 + area + component_height * 8
        if best is None or score > best[0]:
            best = (score, component)
    if best is None:
        return None
    return (best[1].astype(np.uint8) * 255)


def _band_center_x(mask, top_fraction, bottom_fraction):
    height = mask.shape[0]
    top = int(height * top_fraction)
    bottom = int(height * bottom_fraction)
    band = mask[top:bottom, :]
    pixels = cv2.countNonZero(band)
    if pixels < 10:
        return None, 0
    moments = cv2.moments(band)
    if not moments['m00']:
        return None, 0
    return moments['m10'] / moments['m00'], pixels


def analyze_frame(frame, return_debug=False, detect_station=True):
    """Devuelve posición lateral, dirección y confianza de la cinta azul.

    ``desviacion`` centra el chasis en la cinta. ``angulo_linea`` compara el
    tramo lejano contra el cercano para que el controlador reduzca velocidad y
    empiece el giro antes de llegar a la curva.
    """
    height, width = frame.shape[:2]
    # En el montaje físico la cinta está abajo y el borde del acrílico ocupa la
    # parte extrema inferior. Esta ventana omite banda, piezas y chasis.
    roi_top = int(height * 0.48)
    roi_bottom = int(height * 0.92)
    roi = frame[roi_top:roi_bottom, :]
    _hsv, blue = _blue_route_mask(roi)
    red = _station_red_mask(roi) if detect_station else np.zeros(roi.shape[:2], dtype=np.uint8)
    station_red = _has_station_red(red) if detect_station else False
    route = _select_route_component(blue)

    centers = []
    if route is not None:
        for top, bottom in TRACK_BANDS:
            center, pixels = _band_center_x(route, top, bottom)
            centers.append((center, pixels))
    else:
        centers = [(None, 0)] * len(TRACK_BANDS)

    valid = [(index, center, pixels) for index, (center, pixels) in enumerate(centers)
             if center is not None]
    near_center = centers[0][0]
    mid_center = centers[1][0]
    far_center = centers[2][0]
    # La cinta puede estar todavía adelante durante la entrada a una curva. No
    # se debe descartar sólo porque aún no llegue a la franja pegada al
    # chasis: en ese caso se entrega la franja visible más cercana para que la
    # base gire hacia ella lentamente, en vez de iniciar una búsqueda ciega.
    closest_band = next((index for index, center, _ in valid), None)
    route_visible = closest_band is not None
    offset = None
    heading = None
    confidence = 0.0
    if route_visible:
        # El punto medio es el objetivo inmediato del chasis. Mezclarlo con
        # el punto lejano hace que, en una curva cerrada, el robot ordene el
        # giro contrario antes de llegar al vértice. El lejano queda sólo para
        # describir la curva y anticiparla cuando ya esté centrado.
        center_x = (near_center if near_center is not None else
                    mid_center if mid_center is not None else far_center)
        offset = (center_x - width / 2.0) / (width / 2.0)
        visible_centers = [center for center in (near_center, mid_center, far_center)
                           if center is not None]
        # La dirección sólo se calcula cuando hay al menos dos referencias.
        # Con una franja se conserva el giro lateral hacia la cinta y no se
        # inventa una pendiente a partir de un valor inexistente.
        heading = ((visible_centers[-1] - visible_centers[0]) / (width / 2.0)
                   if len(visible_centers) >= 2 else 0.0)
        occupied = min(1.0, sum(pixels for _, _, pixels in valid) / (width * 0.16))
        # Una sola franja tiene confianza suficiente para orientar la base;
        # dos o tres permiten avanzar a velocidad normal.
        confidence = min(1.0, 0.58 + 0.18 * (len(valid) - 1) + 0.16 * occupied)

    reading = {
        'camara': 'chasis',
        'ruta_negra': route_visible,
        'desviacion': round(float(offset), 4) if offset is not None else None,
        'angulo_linea': round(float(heading), 4) if heading is not None else None,
        'confianza_ruta': round(float(confidence), 3),
        'franja_cercana': closest_band,
        # Compatibilidad temporal con consumidores anteriores; la marca útil
        # para la parada es la barra roja.
        'marca_estacion_azul': False,
        'marca_estacion_roja': station_red,
    }
    if not return_debug:
        return reading

    # Vista explicable independiente de la imagen real: no puede confundirse
    # con la cámara original. Gris=zona examinada, verde=cinta aceptada,
    # amarillo=los tres centros que alimentan al controlador.
    debug = np.zeros_like(frame)
    debug[roi_top:roi_bottom, :] = (55, 55, 55)
    debug_roi = debug[roi_top:roi_bottom, :]
    if route is not None:
        debug_roi[route > 0] = (0, 255, 0)
    if cv2.countNonZero(red):
        # Naranja tenue: la barra está visible pero sigue lejos. Rojo vivo:
        # ya cruzó la franja cercana y el controlador debe iniciar el conteo.
        debug_roi[red > 0] = (0, 0, 255) if station_red else (0, 105, 180)
    cv2.rectangle(debug, (0, roi_top), (width - 1, roi_bottom - 1), (255, 0, 0), 3)
    for top, bottom in TRACK_BANDS:
        y = roi_top + int((top + bottom) * roi.shape[0] / 2.0)
        cv2.line(debug, (0, y), (width - 1, y), (0, 210, 255), 2)
    for (top, bottom), (center, _) in zip(TRACK_BANDS, centers):
        if center is not None:
            y = roi_top + int((top + bottom) * roi.shape[0] / 2.0)
            cv2.circle(debug, (int(center), y), 10, (0, 210, 255), -1)
    label = 'RUTA DETECTADA' if route_visible else 'SIN RUTA DETECTADA'
    cv2.putText(debug, label, (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                (0, 255, 0) if route_visible else (0, 0, 255), 2, cv2.LINE_AA)
    values = f"offset={offset if offset is not None else '---'} curva={heading if heading is not None else '---'} conf={confidence:.2f}"
    cv2.putText(debug, values, (15, 68), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                (255, 255, 255), 2, cv2.LINE_AA)
    if station_red:
        cv2.putText(debug, 'ESTACION ROJA: CONTEO ACTIVO', (15, 101),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 255), 2,
                    cv2.LINE_AA)
    return reading, debug


class LineVision(Node):
    def __init__(self):
        super().__init__('line_vision')
        self.bridge = CvBridge()
        self.publisher = self.create_publisher(String, '/assemblyscout/vision/line', 10)
        self.debug_publisher = self.create_publisher(
            Image, '/assemblyscout/vision/debug_image', 10)
        self.create_subscription(Image, '/assemblyscout/base/camera/image', self.callback, 10)

    def callback(self, message):
        try:
            frame = self.bridge.imgmsg_to_cv2(message, desired_encoding='bgr8')
            reading, debug = analyze_frame(frame, return_debug=True)
            self.publisher.publish(String(data=json.dumps(reading, sort_keys=True)))
            self.debug_publisher.publish(self.bridge.cv2_to_imgmsg(debug, encoding='bgr8'))
        except Exception as error:
            self.get_logger().warning(f'No se pudo analizar la cámara base: {error}')


def main(args=None):
    rclpy.init(args=args)
    node = LineVision()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
