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
CRITICIDAD = {'correcto': 'ninguna', 'error_1': 'leve', 'error_2': 'alta'}
ALLOWED = set(CATEGORY_NAMES) | {'inconcluso'}
DESCRIPTIONS = {station: {'correcto': 'Ensamblaje correcto.',
                          'error_1': 'Se detectó error 1.',
                          'error_2': 'Se detectó error 2.'} for station in (1, 2)}

REFERENCE_FILES = {
    1: {'correcto': 'CELDA 1 correcto.jpg', 'error_1': 'Error1 Celda 1.jpg', 'error_2': 'Error 2 Celda 1.jpg'},
    2: {'correcto': 'Celda 2 correcto.jpg', 'error_1': 'Error 1 Celda 2.jpg', 'error_2': 'Error 2 Celda 2.jpg'},
}


def color_examples(station):
    directory = Path(os.environ.get('ASSEMBLYSCOUT_REFERENCIAS', Path.home() / 'Downloads'))
    examples = {category: directory / name for category, name in REFERENCE_FILES[station].items()}
    missing = [str(path) for path in examples.values() if not path.is_file()]
    if missing:
        raise ValueError('Faltan referencias de inspección: ' + ', '.join(missing))
    return examples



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
    scale = min(1.0, 1024 / max(height, width))
    if scale < 1:
        image = cv2.resize(image, (max(1, round(width*scale)), max(1, round(height*scale))), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ValueError(f'No se puede preparar la imagen {path}')
    return base64.b64encode(encoded.tobytes()).decode('ascii')


MODEL = "qwen3-vl:2b-instruct"

PROMPT = """
Analiza exclusivamente el ensamble principal de esta imagen.

Ignora el piso, la mesa, el fondo, los reflejos,
la cinta de navegacion y cualquier objeto externo.

Identifica si existen marcas rojas y azules
sobre el ensamble principal.

No consideres colores de objetos externos.
No inventes colores ni marcas.

La ausencia de marcas es una condicion valida.

Si puedes observar claramente la pieza,
visible debe ser true, incluso cuando
no exista ninguna marca roja ni azul.

Una pieza claramente visible sin marcas debe
tener rojo=false, azul=false y visible=true.

Visible debe ser false solamente cuando
el ensamble esta oculto, desenfocado,
fuera del encuadre o no puede inspeccionarse
con suficiente claridad.

No confundas ausencia de marcas
con falta de visibilidad.

No clasifiques el ensamble.
Solamente identifica las marcas presentes.

Devuelve un objeto JSON con los campos:
rojo, azul, visible y observacion.

Rojo, azul y visible deben ser booleanos.
La observacion debe contener maximo 20 palabras.
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "rojo": {"type": "boolean"},
        "azul": {"type": "boolean"},
        "visible": {"type": "boolean"},
        "observacion": {"type": "string"}
    },
    "required": [
        "rojo",
        "azul",
        "visible",
        "observacion"
    ],
    "additionalProperties": False
}

def consultar_qwen(image, endpoint):

    body = {
        "model": MODEL,
        "stream": False,
        "format": SCHEMA,
        "messages": [{
            "role": "user",
            "content": PROMPT,
            "images": [encoded_image(image)]
        }],
        "options": {
            "temperature": 0,
            "num_ctx": 8192,
            "num_predict": 1024
        }
    }

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(
        req, timeout=600
    ) as response:
        raw = json.load(response)

    return raw

def interpretar_respuesta(raw):

    if not raw.get("done"):
        raise ValueError("Inferencia incompleta")

    if raw.get("done_reason") == "length":
        raise ValueError("Limite de generacion alcanzado")

    content = raw["message"]["content"]
    parsed = json.loads(content)

    for key in ("rojo", "azul", "visible"):
        if type(parsed.get(key)) is not bool:
            raise ValueError(f"Campo invalido: {key}")

    if not isinstance(parsed.get("observacion"), str):
        raise ValueError("Observacion invalida")

    return parsed

def clasificar(station, detection):

    rojo = detection["rojo"]
    azul = detection["azul"]
    visible = detection["visible"]

    if not visible:
        prediction = "inconcluso"

    elif rojo and azul:
        prediction = "error_2"

    elif not rojo and not azul:
        prediction = "correcto"

    elif station == 1 and rojo:
        prediction = "error_1"

    elif station == 2 and azul:
        prediction = "error_1"

    else:
        prediction = "inconcluso"

    return prediction


def classify_with_catalog(
    image,
    station,
    catalog,
    endpoint='http://127.0.0.1:11434/api/chat'
):
    """Clasificador V3: percepcion multimodal y decision determinista."""

    if station not in (1, 2):
        raise ValueError("Celda de inspeccion invalida")

    raw = consultar_qwen(image, endpoint)

    detection = interpretar_respuesta(raw)

    suggestion = clasificar(station, detection)

    if suggestion != 'inconcluso':
        description = DESCRIPTIONS[station][suggestion]
        status = 'Inspección automática pendiente de revisión.'
    else:
        description = 'La imagen no permite proponer una categoría.'
        status = 'La inspección requiere revisión.'

    observation = detection['observacion'].strip()

    if observation:
        status += ' ' + observation

    return {
        'resultado': 'pendiente_revision',
        'criticidad': CRITICIDAD.get(
            suggestion, 'sin determinar'
        ),
        'sugerencia_modelo': suggestion,
        'observacion': status,
        'descripcion': (
            f'Resultado automático: {suggestion}. {description}'
        ),
        'referencias': {}
    }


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
                    criticidad=CRITICIDAD[category],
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
    current_time = max(Path(captures[s]).stat().st_mtime_ns for s in (1, 2))
    previous_images = [latest / f'celda_{s}.png' for s in (1, 2)]
    previous_time = max((p.stat().st_mtime_ns for p in previous_images if p.is_file()), default=-1)
    if current_time >= previous_time:
        tmp_link = root / f'.ultimo-{run_id}'
        tmp_link.unlink(missing_ok=True)
        tmp_link.symlink_to(run_dir.name)
        os.replace(tmp_link, latest)
    return run_dir
