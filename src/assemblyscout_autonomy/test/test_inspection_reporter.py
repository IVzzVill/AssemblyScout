from datetime import datetime

import cv2
import numpy as np

from assemblyscout_autonomy.inspection_reporter import (
    classify_simulated_piece,
    describe_station_result,
    write_report,
)


def frame_with(color):
    frame = np.full((240, 320, 3), 120, dtype=np.uint8)
    cv2.rectangle(frame, (100, 70), (220, 180), color, -1)
    return frame


def test_classifies_simulation_colors():
    correct = classify_simulated_piece(frame_with((40, 180, 60)))
    mild = classify_simulated_piece(frame_with((0, 140, 255)))
    critical = classify_simulated_piece(frame_with((35, 5, 110)))
    assert correct['resultado'] == 'correcta'
    assert correct['criticidad'] == 'no crítica'
    assert mild['resultado'] == 'error_1'
    assert mild['criticidad'] == 'leve'
    assert critical['resultado'] == 'error_2'
    assert critical['criticidad'] == 'crítica'


def test_describes_each_station_without_color_labels():
    assert describe_station_result(1, 'correcta') == (
        'Disco perforado con ambos calipers y jefatura de montaje tipo Torx.')
    assert describe_station_result(1, 'error_1') == (
        'Disco perforado con ambos calipers, sin jefatura de montaje tipo Torx.')
    assert describe_station_result(1, 'error_2') == (
        'Disco perforado sin un caliper y sin jefatura de montaje tipo Torx.')
    assert describe_station_result(2, 'error_2') == (
        'Disco completo sin un brazo de anclaje y sin eje dentado.')


def test_writes_report_and_stable_latest_link(tmp_path):
    first = tmp_path / 'first.png'
    second = tmp_path / 'second.png'
    cv2.imwrite(str(first), frame_with((40, 180, 60)))
    cv2.imwrite(str(second), frame_with((0, 140, 255)))
    findings = {
        1: classify_simulated_piece(frame_with((40, 180, 60))),
        2: classify_simulated_piece(frame_with((0, 140, 255))),
    }
    for station, finding in findings.items():
        finding['descripcion'] = describe_station_result(
            station, finding['resultado'])
    report = write_report(
        tmp_path, {1: first, 2: second}, findings, 'Análisis local de prueba.',
        created_at=datetime(2026, 11, 30, 16, 30, 0))

    assert (report / 'reporte.html').is_file()
    assert (report / 'resultado.json').is_file()
    assert (tmp_path / 'ultimo').is_symlink()
    assert (tmp_path / 'ultimo' / 'reporte.html').is_file()
