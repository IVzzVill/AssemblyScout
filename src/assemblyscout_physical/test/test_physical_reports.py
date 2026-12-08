import io
import json

import cv2
import numpy as np
import pytest

from assemblyscout_physical.physical_reports import (
    catalog_examples, classify_with_catalog, mission_findings, mission_pairs, write_physical_report,
)
from assemblyscout_physical.physical_inspection_agent import refresh_mission_reports


def make_catalog(tmp_path, station=1):
    for label in ('CORRECTO', 'ERROR 1', 'ERROR 2'):
        folder = tmp_path / f'{label} CELDA {station}'
        folder.mkdir()
        assert cv2.imwrite(str(folder / 'ejemplo.jpg'), np.full((20, 20, 3), 120, np.uint8))


def test_catalog_labels_are_separate_by_cell(tmp_path):
    make_catalog(tmp_path)
    refs = catalog_examples(tmp_path, 1)
    assert set(refs) == {'correcto', 'error_1', 'error_2'}
    assert refs['error_1'].parent.name == 'ERROR 1 CELDA 1'
    with pytest.raises(ValueError):
        catalog_examples(tmp_path, 2)


@pytest.mark.parametrize(
    "station,red,blue,visible,expected,critical",
    [
        (1, False, False, True, "correcto", "ninguna"),
        (1, True, False, True, "error_1", "leve"),
        (1, True, True, True, "error_2", "alta"),
        (1, False, True, True, "inconcluso", "sin determinar"),
        (2, False, False, True, "correcto", "ninguna"),
        (2, False, True, True, "error_1", "leve"),
        (2, True, True, True, "error_2", "alta"),
        (2, True, False, True, "inconcluso", "sin determinar"),
        (1, False, False, False, "inconcluso", "sin determinar"),
        (2, True, True, False, "inconcluso", "sin determinar"),
    ]
)
def test_model_suggestion_never_becomes_confirmed_result(
    tmp_path, monkeypatch, station,
    red, blue, visible, expected, critical
):

    image = tmp_path / 'actual.png'

    assert cv2.imwrite(
        str(image),
        np.full((20, 20, 3), 120, np.uint8)
    )

    captured = {}

    def fake_open(request, timeout):

        captured.update(json.loads(request.data))

        detection = {
            'rojo': red,
            'azul': blue,
            'visible': visible,
            'observacion': 'Evidencia visual de prueba'
        }

        result = {
            'done': True,
            'done_reason': 'stop',
            'message': {
                'content': json.dumps(detection)
            }
        }

        return io.BytesIO(
            json.dumps(result).encode()
        )

    monkeypatch.setattr(
        'urllib.request.urlopen',
        fake_open
    )

    result = classify_with_catalog(
        image, station, tmp_path
    )

    assert result['sugerencia_modelo'] == expected
    assert result['resultado'] == 'pendiente_revision'
    assert result['criticidad'] == critical
    assert result['referencias'] == {}

    assert len(captured['messages'][0]['images']) == 1
    assert captured['options']['num_ctx'] == 8192
    assert captured['options']['num_predict'] == 1024

    assert isinstance(captured['format'], dict)
    assert 'Evidencia visual de prueba' in result['observacion']

    assert set(result) == {
        'resultado',
        'criticidad',
        'sugerencia_modelo',
        'observacion',
        'descripcion',
        'referencias'
    }


def test_invalid_qwen_response_is_not_approved(
    tmp_path, monkeypatch
):

    image = tmp_path / 'actual.png'

    assert cv2.imwrite(
        str(image),
        np.full((20, 20, 3), 120, np.uint8)
    )

    def fake_open(request, timeout):

        result = {
            'done': True,
            'message': {
                'content': '{"rojo": false,'
            }
        }

        return io.BytesIO(
            json.dumps(result).encode()
        )

    monkeypatch.setattr(
        'urllib.request.urlopen',
        fake_open
    )

    with pytest.raises(ValueError):
        classify_with_catalog(image, 1, tmp_path)


def test_pairing_never_combines_distinct_or_ambiguous_runs(tmp_path):
    one = tmp_path / 'inspeccion_celda1_20261205_100000_ab_run123456abcdef.png'
    two = tmp_path / 'inspeccion_celda2_20261205_100100_cd_run123456abcdef.png'
    other = tmp_path / 'inspeccion_celda2_20261205_100200_ef_run987654abcdef.png'
    for path in (one, two, other):
        path.touch()
    assert mission_pairs(tmp_path) == {'123456abcdef': {1: one, 2: two}}
    (tmp_path / 'inspeccion_celda1_20261205_100001_zz_run123456abcdef.png').touch()
    assert mission_pairs(tmp_path) == {}


def test_pending_and_completed_report_preserves_images_and_style(tmp_path):
    images = {1: tmp_path / 'one.png', 2: tmp_path / 'two.png'}
    for image in images.values():
        image.write_bytes(b'example')
    findings = mission_findings(images, tmp_path / 'analyses')
    root = tmp_path / 'reports'
    result = write_physical_report(root, '123456abcdef', images, findings)
    assert (result / 'celda_1.png').read_bytes() == b'example'
    assert (root / 'ultimo' / 'reporte.html').is_file()
    data = json.loads((result / 'resultado.json').read_text())
    assert data['tipo'] == 'fisico' and data['celdas']['1']['sugerencia_modelo'] == 'inconcluso'
    page = (result / 'reporte.html').read_text()
    assert 'Reporte de inspección AssemblyScout' in page and 'Celda 1' in page and 'Celda 2' in page


def test_watcher_writes_report_while_qwen_pending_and_updates(tmp_path):
    run_id = 'abc123def456'
    one = tmp_path / f'inspeccion_celda1_20261205_x_run{run_id}.png'
    two = tmp_path / f'inspeccion_celda2_20261205_y_run{run_id}.png'
    one.write_bytes(b'one')
    two.write_bytes(b'two')
    analyses = tmp_path / 'reportes_qwen'
    refresh_mission_reports(tmp_path, analyses)
    output = tmp_path / 'reportes_fisicos' / run_id / 'resultado.json'
    assert json.loads(output.read_text())['celdas']['1']['sugerencia_modelo'] == 'inconcluso'
    analyses.mkdir()
    finding = {'resultado': 'pendiente_revision', 'criticidad': 'sin determinar',
               'descripcion': 'Propuesta error 1', 'observacion': 'Verificar', 'sugerencia_modelo': 'error_1'}
    (analyses / (one.stem + '.json')).write_text(json.dumps({'clasificacion_preliminar': finding}))
    refresh_mission_reports(tmp_path, analyses)
    data = json.loads(output.read_text())
    assert data['celdas']['1']['sugerencia_modelo'] == 'error_1'
    assert data['celdas']['2']['sugerencia_modelo'] == 'inconcluso'


def test_operator_feedback_survives_agent_refresh_and_becomes_reference(tmp_path):
    make_catalog(tmp_path)
    run_id = 'abc123def456'
    images = {n: tmp_path / f'inspeccion_celda{n}_20261205_x_run{run_id}.png' for n in (1, 2)}
    for image in images.values():
        image.write_bytes(b'image')
    feedback = tmp_path / 'feedback'
    feedback.mkdir()
    (feedback / f'{run_id}.json').write_text(json.dumps({'celdas': {
        str(n): {'resultado': 'correcto', 'imagen': str(images[n])} for n in (1, 2)}}))
    refresh_mission_reports(tmp_path, tmp_path / 'reportes_qwen')
    data = json.loads((tmp_path / 'reportes_fisicos' / run_id / 'resultado.json').read_text())
    assert all(data['celdas'][str(n)]['resultado'] == 'correcto' for n in (1, 2))
    assert catalog_examples(tmp_path, 1, feedback_dir=feedback)['correcto'] == images[1]
    assert catalog_examples(tmp_path, 1, exclude=images[1], feedback_dir=feedback)['correcto'] != images[1]
