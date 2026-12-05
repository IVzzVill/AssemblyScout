import json
from pathlib import Path
from unittest.mock import patch

from assemblyscout_physical.physical_report_chat import ask_qwen, load_reports, report_context


def test_physical_reports_read_only_and_ignore_other_data(tmp_path):
    folder = tmp_path / 'abc'
    folder.mkdir()
    path = folder / 'resultado.json'
    source = {'tipo': 'fisico', 'generado_en': '2026-12-05T12:00:00',
              'recorrido_id': 'abc', 'celdas': {'1': {'resultado': 'pendiente_revision',
              'sugerencia_modelo': 'error_1'}}}
    path.write_text(json.dumps(source), encoding='utf-8')
    before = path.read_bytes()
    (tmp_path / 'ultimo').symlink_to(folder, target_is_directory=True)
    bad = tmp_path / 'bad'
    bad.mkdir()
    (bad / 'resultado.json').write_text('{')
    reports = load_reports(tmp_path)
    assert reports == [source]
    assert path.read_bytes() == before
    assert 'pendiente_revision' in report_context(reports)
    assert 'error_1' in report_context(reports)


def test_empty_report_does_not_call_model(tmp_path):
    with patch('urllib.request.urlopen', side_effect=AssertionError('No debe consultar Ollama')):
        assert 'no hay reportes' in ask_qwen('¿Qué pasó?', load_reports(tmp_path))
