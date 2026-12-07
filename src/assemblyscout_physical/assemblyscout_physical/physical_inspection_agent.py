"""Analiza capturas reales en la computadora; no controla el robot."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import html
import json
from pathlib import Path
import re
import time
import urllib.request

if __package__:
    from .physical_reports import RUN_NAME, classify_with_catalog, mission_pairs, mission_findings, write_physical_report
else:
    from physical_reports import RUN_NAME, classify_with_catalog, mission_pairs, mission_findings, write_physical_report


NAME = re.compile(r'inspeccion_celda([12])_[A-Za-z0-9_-]+\.png\Z')
PROMPT = ('Observa esta fotografía real de una pieza en una mesa. Describe lo que se ve, '
          'si la pieza aparece completa y si la iluminación permite revisarla. Menciona '
          'posibles anomalías solo si son visibles; no inventes defectos ni piezas ocultas. '
          'Sin una referencia y validación humana no certifiques que es correcta o defectuosa. '
          'Responde en español de forma breve e indica explícitamente si la imagen es insuficiente.')


def analyze(path, endpoint='http://127.0.0.1:11434/api/chat', reference=None):
    image = base64.b64encode(path.read_bytes()).decode('ascii')
    images = [image]
    prompt = PROMPT
    if reference is not None:
        images.insert(0, base64.b64encode(reference.read_bytes()).decode('ascii'))
        prompt = ('La primera imagen es una referencia etiquetada como ensamblaje correcto '
                  'por el operador; la segunda es la inspección actual de la misma celda. '
                  'Compara solo características claramente visibles en ambas; diferencias de '
                  'ángulo, luz u ocultamiento pueden impedir la comparación. La referencia '
                  'no demuestra que otras imágenes sean correctas. ' + PROMPT)
    body = json.dumps({'model': 'qwen3-vl:2b-instruct', 'stream': False,
                       'messages': [{'role': 'user', 'content': prompt, 'images': images}],
                       'options': {'temperature': 0, 'num_predict': 250}}).encode()
    request = urllib.request.Request(endpoint, data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=600) as response:
        result = json.load(response)
    answer = result.get('message', {}).get('content', '').strip()
    if not result.get('done') or not answer:
        raise ValueError('Qwen no devolvió una respuesta completa')
    return answer


def save_report(image, report_dir, analysis, reference=None, finding=None):
    match = NAME.fullmatch(image.name)
    if not match:
        raise ValueError('Nombre de imagen no válido')
    report_dir.mkdir(parents=True, exist_ok=True)
    data = {'imagen': image.name, 'celda': int(match.group(1)),
            'generado_en': datetime.now().isoformat(timespec='seconds'),
            'modelo': 'qwen3-vl:2b-instruct', 'analisis': analysis,
            'referencia_correcta': str(reference) if reference else None,
            'clasificacion_preliminar': finding,
            'estado': 'observacion_preliminar_requiere_revision_humana'}
    (report_dir / (image.stem + '.html')).write_text(
        '<!doctype html><meta charset="utf-8"><title>Inspección física</title>'
        f'<h1>Celda {data["celda"]}: observación preliminar</h1>'
        f'<p>{html.escape(image.name)}</p><img style="max-width:100%" src="../{html.escape(image.name, quote=True)}">'
        f'<p>Requiere revisión humana; no es una certificación.</p><pre>{html.escape(analysis)}</pre>', encoding='utf-8')
    dest = report_dir / (image.stem + '.json')
    temporary = dest.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(dest)
    return dest


def refresh_mission_reports(directory, reports):
    for run_id, images in mission_pairs(directory).items():
        report_dir = directory / 'reportes_fisicos' / run_id
        findings = mission_findings(images, reports)
        try:
            old = json.loads((report_dir / 'resultado.json').read_text(encoding='utf-8'))
        except (OSError, ValueError, TypeError):
            old = {}
        if old.get('celdas') == {str(k): v for k, v in findings.items()}:
            continue
        try:
            print('Reporte del recorrido:', write_physical_report(directory / 'reportes_fisicos', run_id, images, findings), flush=True)
        except (OSError, ValueError) as error:
            print('Reporte pendiente:', error, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', required=True)
    parser.add_argument('--catalog', default=str(Path.home() / 'Downloads' / 'PIEZAS'))
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    directory = Path(args.directory).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    reports = directory / 'reportes_qwen'
    initial = sorted((p for p in directory.glob('inspeccion_celda*.png') if NAME.fullmatch(p.name)),
                     key=lambda p: p.stat().st_mtime)
    newest = {NAME.fullmatch(p.name).group(1): p for p in initial}
    ignored = {p.name for p in initial if not RUN_NAME.fullmatch(p.name) and p not in newest.values()}
    print('Agente Qwen observando:', directory, flush=True)
    executor = ThreadPoolExecutor(max_workers=1)
    job = None
    retry_after = {}
    try:
        while True:
            refresh_mission_reports(directory, reports)
            if job is not None and job[1].done():
                image, future = job
                try:
                    finding = future.result()
                    print('Reporte:', save_report(image, reports, finding['observacion'], finding=finding), flush=True)
                    refresh_mission_reports(directory, reports)
                except Exception as error:
                    print('Análisis pendiente:', image.name, type(error).__name__, str(error), flush=True)
                    retry_after[image.name] = time.monotonic() + 30
                job = None
            if job is None:
                candidates = [p for p in directory.glob('inspeccion_celda*.png') if RUN_NAME.fullmatch(p.name)]
                latest = max(candidates, key=lambda p: p.stat().st_mtime, default=None)
                current_run = RUN_NAME.fullmatch(latest.name).group(2) if latest else None
                for image in sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True):
                    if RUN_NAME.fullmatch(image.name).group(2) != current_run:
                        continue
                    if (not NAME.fullmatch(image.name) or image.name in ignored
                            or (reports / (image.stem + '.json')).exists()
                            or time.monotonic() < retry_after.get(image.name, 0)):
                        continue
                    print('Analizando:', image.name, flush=True)
                    station = int(NAME.fullmatch(image.name).group(1))
                    job = (image, executor.submit(classify_with_catalog, image, station, args.catalog))
                    break
            if not args.watch and job is None:
                break
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


if __name__ == '__main__':
    main()
