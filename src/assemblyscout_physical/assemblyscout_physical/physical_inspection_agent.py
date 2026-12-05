"""Analiza capturas reales en la computadora; no controla el robot."""
import argparse
import base64
from datetime import datetime
import html
import json
from pathlib import Path
import re
import time
import urllib.request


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


def save_report(image, report_dir, analysis, reference=None):
    match = NAME.fullmatch(image.name)
    if not match:
        raise ValueError('Nombre de imagen no válido')
    report_dir.mkdir(parents=True, exist_ok=True)
    data = {'imagen': image.name, 'celda': int(match.group(1)),
            'generado_en': datetime.now().isoformat(timespec='seconds'),
            'modelo': 'qwen3-vl:2b-instruct', 'analisis': analysis,
            'referencia_correcta': str(reference) if reference else None,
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', required=True)
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    directory = Path(args.directory).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    reports = directory / 'reportes_qwen'
    initial = sorted((p for p in directory.glob('inspeccion_celda*.png') if NAME.fullmatch(p.name)),
                     key=lambda p: p.stat().st_mtime)
    newest = {NAME.fullmatch(p.name).group(1): p for p in initial}
    ignored = {p.name for p in initial if p not in newest.values()}
    print('Agente Qwen observando:', directory, flush=True)
    while True:
        for image in sorted(directory.glob('inspeccion_celda*.png')):
            if not NAME.fullmatch(image.name) or image.name in ignored or (reports / (image.stem + '.json')).exists():
                continue
            try:
                print('Analizando:', image.name, flush=True)
                reference = directory / 'referencias_correctas' / f'celda_{NAME.fullmatch(image.name).group(1)}.png'
                reference = reference if reference.is_file() else None
                print('Reporte:', save_report(image, reports, analyze(image, reference=reference), reference), flush=True)
            except (OSError, ValueError) as error:
                print('Análisis pendiente:', image.name, str(error), flush=True)
        if not args.watch:
            break
        time.sleep(10)


if __name__ == '__main__':
    main()
