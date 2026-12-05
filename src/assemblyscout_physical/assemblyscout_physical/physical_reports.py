"""Referencias y reportes de inspección física, separados de la simulación."""
import base64
from datetime import datetime
import html
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import urllib.request

import cv2

RUN_NAME = re.compile(r'inspeccion_celda([12])_[A-Za-z0-9_-]+_run([0-9a-f]{12})\.png\Z')
CATEGORY_NAMES = {'correcto': 'CORRECTO', 'error_1': 'ERROR 1', 'error_2': 'ERROR 2'}
ALLOWED = set(CATEGORY_NAMES) | {'inconcluso'}
DESCRIPTIONS = {
    1: {'correcto': 'Disco perforado con ambos calipers y jefatura de montaje tipo Torx.',
        'error_1': 'Disco perforado con ambos calipers, sin jefatura de montaje tipo Torx.',
        'error_2': 'Disco perforado sin un caliper y sin jefatura de montaje tipo Torx.'},
    2: {'correcto': 'Disco completo con eje dentado en la jefatura de montaje y ambos brazos de anclaje.',
        'error_1': 'Disco completo sin un brazo de anclaje, con eje dentado en la jefatura de montaje.',
        'error_2': 'Disco completo sin un brazo de anclaje y sin eje dentado.'},
}


def catalog_examples(root, station, exclude=None, feedback_dir=None):
    """Un ejemplo por categoría; no cambia ni copia el catálogo del operador."""
    examples = {}
    for category, label in CATEGORY_NAMES.items():
        folder = Path(root) / f'{label} CELDA {station}'
        files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg', '.png')) if folder.is_dir() else []
        if exclude is not None:
            files = [p for p in files if p.resolve() != Path(exclude).resolve()]
        if not files:
            raise ValueError(f'Faltan ejemplos: {folder}')
        examples[category] = files[len(files)//2]
    # Las revisiones humanas son ejemplos de referencia, no entrenamiento del modelo.
    if feedback_dir is not None and Path(feedback_dir).is_dir():
        for record in sorted(Path(feedback_dir).glob('*.json'), key=lambda p: p.stat().st_mtime):
            try:
                data = json.loads(record.read_text(encoding='utf-8'))
                reviewed = data['celdas'][str(station)]
                category = reviewed['resultado']
                image = Path(reviewed['imagen'])
                if category in examples and image.is_file() and (exclude is None or image.resolve() != Path(exclude).resolve()):
                    examples[category] = image
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return examples


def encoded_image(path):
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f'No se puede leer la imagen {path}')
    height, width = image.shape[:2]
    scale = min(1.0, 640 / max(height, width))
    if scale < 1:
        image = cv2.resize(image, (max(1, round(width*scale)), max(1, round(height*scale))), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ValueError(f'No se puede preparar la imagen {path}')
    return base64.b64encode(encoded.tobytes()).decode('ascii')


def classify_with_catalog(image, station, catalog, endpoint='http://127.0.0.1:11434/api/chat'):
    examples = catalog_examples(catalog, station, exclude=image, feedback_dir=Path(image).parent / 'feedback')
    labels = list(CATEGORY_NAMES)
    images = [encoded_image(examples[key]) for key in labels] + [encoded_image(image)]
    prompt = (f'Analiza la celda {station}. Recibes cuatro imágenes en este orden: '
              'ejemplo etiquetado correcto, ejemplo error_1, ejemplo error_2, y captura actual. '
              f'Definiciones proporcionadas por el operador: {json.dumps(DESCRIPTIONS[station], ensure_ascii=False)}. '
              'Compara exclusivamente rasgos de ensamble claramente visibles; no confundas '
              'iluminación, fondo ni ángulo con defectos. Si la captura está cortada, quemada, '
              'borrosa o no permite distinguir los tres ejemplos, usa inconcluso. '
              'No inventes componentes ni certificaciones. Devuelve JSON con claves '
              'sugerencia (correcto, error_1, error_2 o inconcluso) y observacion (texto breve en español). '
              'La sugerencia es preliminar y necesita revisión humana.')
    body = json.dumps({'model': 'qwen3-vl:2b-instruct', 'stream': False, 'format': 'json',
                       'messages': [{'role': 'user', 'content': prompt, 'images': images}],
                       'options': {'temperature': 0, 'num_predict': 250, 'num_ctx': 8192}}).encode()
    req = urllib.request.Request(endpoint, data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=600) as response:
        result = json.load(response)
    if not result.get('done'):
        raise ValueError('Qwen no completó el análisis')
    try:
        parsed = json.loads(result['message']['content'])
        suggestion = parsed.get('sugerencia', 'inconcluso')
        observation = parsed.get('observacion', '')
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        raise ValueError('Qwen no devolvió un resultado estructurado válido') from error
    if not isinstance(suggestion, str) or suggestion not in ALLOWED or not isinstance(observation, str) or not observation.strip():
        raise ValueError('Qwen devolvió una categoría u observación inválida')
    description = (DESCRIPTIONS[station][suggestion] if suggestion != 'inconcluso'
                   else 'La imagen no permite proponer una categoría.')
    return {'resultado': 'pendiente_revision', 'criticidad': 'sin determinar',
            'sugerencia_modelo': suggestion, 'observacion': observation.strip(),
            'descripcion': f'Resultado automático: {suggestion}. {description}',
            'referencias': {key: str(value) for key, value in examples.items()}}


def mission_pairs(directory):
    pairs = {}
    for image in sorted(Path(directory).glob('inspeccion_celda*.png')):
        match = RUN_NAME.fullmatch(image.name)
        if match:
            station, run_id = int(match.group(1)), match.group(2)
            # Dos capturas de la misma celda pueden resultar ambiguas: no
            # mezclar ni elegir silenciosamente si se duplicó una inspección.
            slots = pairs.setdefault(run_id, {})
            if station in slots:
                slots[station] = None
            else:
                slots[station] = image
    return {run: pair for run, pair in pairs.items()
            if set(pair) == {1, 2} and all(pair.values())}


def mission_findings(images, analysis_dir):
    findings = {}
    for station, image in images.items():
        try:
            item = json.loads((Path(analysis_dir) / (image.stem + '.json')).read_text(encoding='utf-8'))
            finding = item.get('clasificacion_preliminar')
            if not isinstance(finding, dict):
                raise ValueError('Falta análisis estructurado')
            if not all(isinstance(finding.get(k), str) for k in ('resultado', 'criticidad', 'descripcion', 'observacion')):
                raise ValueError('Análisis incompleto')
            findings[station] = finding
        except (OSError, ValueError, TypeError):
            findings[station] = {'resultado': 'pendiente_revision', 'criticidad': 'sin determinar',
                'sugerencia_modelo': 'inconcluso', 'descripcion': 'Análisis de Qwen pendiente.',
                'observacion': 'No se ha completado el análisis; la imagen requiere revisión humana.'}
        match = RUN_NAME.fullmatch(image.name)
        if match:
            try:
                feedback_path = image.parent / 'feedback' / (match.group(2) + '.json')
                reviewed = json.loads(feedback_path.read_text(encoding='utf-8'))['celdas'][str(station)]
                category = reviewed['resultado']
                if category not in CATEGORY_NAMES:
                    raise ValueError('Categoría inválida')
                findings[station] = dict(findings[station], resultado=category,
                    descripcion=f'Resultado: {CATEGORY_NAMES[category]}. {DESCRIPTIONS[station][category]}',
                    observacion=DESCRIPTIONS[station][category],
                    criticidad='sin defectos reportados' if category == 'correcto' else 'por evaluar',
                    origen_resultado='confirmado_por_operador')
            except (OSError, ValueError, KeyError, TypeError):
                pass
    return findings


def _atomic_text(path, value):
    temp = None
    try:
        with tempfile.NamedTemporaryFile('w', dir=path.parent, encoding='utf-8', delete=False) as file:
            temp = Path(file.name)
            file.write(value)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def write_physical_report(report_root, run_id, captures, findings):
    if not re.fullmatch(r'[0-9a-f]{12}', run_id) or set(captures) != {1, 2} or set(findings) != {1, 2}:
        raise ValueError('El reporte requiere una misión válida y ambas celdas')
    root = Path(report_root)
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    for station in (1, 2):
        shutil.copy2(captures[station], run_dir / f'celda_{station}.png')
    conclusion = '\n\n'.join(f'Celda {s}: {findings[s].get("descripcion", "Análisis pendiente.")}' for s in (1, 2))
    payload = {'generado_en': datetime.now().isoformat(timespec='seconds'), 'tipo': 'fisico',
               'recorrido_id': run_id, 'celdas': {str(s): findings[s] for s in (1, 2)},
               'analisis_vlm_local': conclusion}
    rows = ''.join(
        '<section><h2>Celda {s}</h2><img src="celda_{s}.png" alt="Captura de celda {s}">'
        '<p><strong>{description}</strong><br>Criticidad: {critical}</p><p>{observation}</p></section>'.format(
            s=s, description=html.escape(findings[s]['descripcion']),
            critical=html.escape(findings[s]['criticidad']),
            observation=html.escape(findings[s].get('observacion', ''))) for s in (1, 2))
    page = ('<!doctype html><html lang="es"><meta charset="utf-8"><title>Reporte AssemblyScout</title><style>'
            'body{font-family:sans-serif;max-width:1000px;margin:32px auto;color:#18212b}'
            'section{display:inline-block;vertical-align:top;width:46%;margin:1%;padding:14px;border:1px solid #ccd6df;border-radius:8px}'
            'img{width:100%;height:auto;background:#20252b}'
            'pre{white-space:pre-wrap;background:#f3f6f8;padding:14px;border-radius:8px}'
            '</style><h1>Reporte de inspección AssemblyScout</h1><p>Generado: ' + html.escape(payload['generado_en']) +
            '</p>' + rows + '<h2>Resultado de la inspección</h2><pre>' + html.escape(payload['analisis_vlm_local']) + '</pre></html>')
    _atomic_text(run_dir / 'reporte.html', page)
    _atomic_text(run_dir / 'resultado.json', json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    latest = root / 'ultimo'
    if latest.exists() and not latest.is_symlink():
        raise ValueError(f'No se reemplaza un archivo o directorio existente: {latest}')
    tmp_link = root / f'.ultimo-{run_id}'
    tmp_link.unlink(missing_ok=True)
    tmp_link.symlink_to(run_dir.name)
    os.replace(tmp_link, latest)
    return run_dir
