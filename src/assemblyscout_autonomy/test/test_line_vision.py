import cv2
import numpy as np

from assemblyscout_autonomy.line_vision import analyze_frame


def blank_frame():
    return np.full((480, 640, 3), 145, dtype=np.uint8)


ROUTE_BLUE = (242, 64, 12)


def test_detects_centered_black_tape_in_multiple_floor_bands():
    frame = blank_frame()
    cv2.line(frame, (320, 450), (320, 235), ROUTE_BLUE, 22)

    reading = analyze_frame(frame)

    assert reading['ruta_negra'] is True
    assert reading['confianza_ruta'] >= 0.55
    assert abs(reading['desviacion']) < 0.06
    assert abs(reading['angulo_linea']) < 0.06


def test_reports_curve_direction_from_far_tape():
    frame = blank_frame()
    cv2.polylines(frame, [np.array([(275, 450), (295, 390), (340, 330), (405, 250)])],
                  False, ROUTE_BLUE, 22)

    reading = analyze_frame(frame)

    assert reading['ruta_negra'] is True
    # La ruta se desplaza a la derecha conforme queda más lejos de la cámara.
    assert reading['angulo_linea'] > 0.10


def test_keeps_a_partial_tape_visible_only_in_the_far_band():
    frame = blank_frame()
    # Cinta que apenas asoma por el borde izquierdo, delante del chasis.
    cv2.line(frame, (22, 255), (85, 300), ROUTE_BLUE, 20)

    reading = analyze_frame(frame)

    assert reading['ruta_negra'] is True
    assert reading['franja_cercana'] == 2
    assert reading['desviacion'] < -0.65


def test_keeps_wide_near_tape_from_low_downward_camera():
    frame = blank_frame()
    # Con la cámara baja, la cinta de primer plano ocupa más de 22 % del ROI.
    cv2.rectangle(frame, (210, 300), (470, 440), ROUTE_BLUE, -1)

    reading = analyze_frame(frame)

    assert reading['ruta_negra'] is True
    assert reading['franja_cercana'] == 0


def test_does_not_trigger_red_station_while_it_is_still_far_away():
    frame = blank_frame()
    cv2.line(frame, (320, 450), (320, 235), ROUTE_BLUE, 22)
    # Esta barra cae en la franja media: puede verse en la cámara, pero el
    # chasis todavía no llegó a ella y no debe iniciar el conteo.
    cv2.rectangle(frame, (230, 340), (420, 365), (0, 0, 255), -1)

    reading = analyze_frame(frame)

    assert reading['marca_estacion_azul'] is False
    assert reading['marca_estacion_roja'] is False


def test_triggers_red_station_only_when_it_reaches_the_near_tracking_band():
    frame = blank_frame()
    cv2.line(frame, (320, 450), (320, 235), ROUTE_BLUE, 22)
    # Barra ya dentro de la franja inferior que alimenta el control del robot.
    cv2.rectangle(frame, (230, 390), (420, 420), (0, 0, 255), -1)

    reading = analyze_frame(frame)

    assert reading['ruta_negra'] is True
    assert reading['marca_estacion_roja'] is True


def test_ignores_robot_shadow_even_when_it_crosses_the_floor():
    frame = blank_frame()
    cv2.rectangle(frame, (80, 270), (560, 440), (25, 25, 25), -1)

    reading = analyze_frame(frame)

    assert reading['ruta_negra'] is False


def test_physical_mode_preserves_route_measurements_without_legacy_red_detection():
    image = blank_frame()
    cv2.line(image, (320, 450), (320, 235), ROUTE_BLUE, 22)
    cv2.rectangle(image, (230, 390), (420, 420), (0, 0, 255), -1)
    normal = analyze_frame(image)
    physical = analyze_frame(image, detect_station=False)
    for key in ('ruta_negra', 'desviacion', 'angulo_linea', 'confianza_ruta', 'franja_cercana'):
        assert physical[key] == normal[key]
    assert normal['marca_estacion_roja'] and not physical['marca_estacion_roja']
