import json
import base64
import io
from assemblyscout_physical.physical_inspection_agent import analyze, save_report


def test_physical_report_remains_preliminary_and_escapes_html(tmp_path):
    image = tmp_path / 'inspeccion_celda2_20261205_ab.png'
    image.touch()
    path = save_report(image, tmp_path / 'reportes_qwen', '<pieza> no visible')
    data = json.loads(path.read_text())
    assert data['celda'] == 2
    assert data['estado'] == 'observacion_preliminar_requiere_revision_humana'
    assert '&lt;pieza&gt;' in path.with_suffix('.html').read_text()


def test_analysis_sends_reference_before_current_image(tmp_path, monkeypatch):
    current = tmp_path / 'current.png'
    reference = tmp_path / 'reference.png'
    current.write_bytes(b'current')
    reference.write_bytes(b'reference')
    sent = {}

    def fake_open(request, timeout):
        sent.update(json.loads(request.data))
        return io.BytesIO(b'{"done": true, "message": {"content": "observacion"}}')

    monkeypatch.setattr('urllib.request.urlopen', fake_open)
    assert analyze(current, reference=reference) == 'observacion'
    message = sent['messages'][0]
    assert [base64.b64decode(i) for i in message['images']] == [b'reference', b'current']
    assert 'primera imagen' in message['content']
