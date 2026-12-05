import json
from assemblyscout_physical.physical_inspection_agent import save_report


def test_physical_report_remains_preliminary_and_escapes_html(tmp_path):
    image = tmp_path / 'inspeccion_celda2_20261205_ab.png'
    image.touch()
    path = save_report(image, tmp_path / 'reportes_qwen', '<pieza> no visible')
    data = json.loads(path.read_text())
    assert data['celda'] == 2
    assert data['estado'] == 'observacion_preliminar_requiere_revision_humana'
    assert '&lt;pieza&gt;' in path.with_suffix('.html').read_text()
