"""Inventario local de fotos etiquetadas; no entrena ni separa datos automáticamente."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path

from PIL import Image

FOLDERS = {1: {'correcto': 'CORRECTO CELDA 1', 'error_1': 'ERROR 1 CELDA 1', 'error_2': 'ERROR 2 CELDA 1'},
           2: {'correcto': 'CORRECTO CELDA 2', 'error_1': 'ERROR 1 CELDA 2', 'error_2': 'ERROR 2 CELDA 2'}}


def inspect_image(path):
    with Image.open(path) as image:
        exif = image.getexif()
        camera = str(exif.get(272) or 'desconocida')
        original = exif.get(36867) or exif.get(306)
        width, height = image.size
    try:
        timestamp = datetime.strptime(str(original), '%Y:%m:%d %H:%M:%S')
    except (TypeError, ValueError):
        timestamp = None
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(chunk)
    return {'archivo': str(path), 'sha256': sha.hexdigest(), 'camara': camera,
            'fecha_exif': timestamp.isoformat(timespec='seconds') if timestamp else None,
            'dimensiones': [width, height], '_timestamp': timestamp}


def audit_catalog(root, gap_seconds=300):
    root = Path(root).expanduser()
    result = {'catalogo': str(root), 'imagenes': [], 'categorias': {},
              'advertencia': 'Grupos inferidos por cámara, categoría y proximidad temporal; confirmar sesiones y piezas antes de entrenar o evaluar.'}
    for cell, categories in FOLDERS.items():
        for label, folder in categories.items():
            directory = root / folder
            files = sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg', '.png')) if directory.is_dir() else []
            entries = []
            for path in files:
                entry = inspect_image(path)
                entry.update({'celda': cell, 'categoria': label})
                entries.append(entry)
            entries.sort(key=lambda e: (e['camara'], e['_timestamp'] or datetime.min, e['archivo']))
            group = 0
            previous_camera = None
            previous_time = None
            for entry in entries:
                timestamp = entry.pop('_timestamp')
                camera = entry['camara']
                if (camera != previous_camera or (timestamp is not None and previous_time is not None
                    and (timestamp-previous_time).total_seconds() > gap_seconds)):
                    group += 1
                entry['grupo_provisional'] = f'celda{cell}_{label}_{group}'
                previous_camera = camera
                previous_time = timestamp
            groups = {e['grupo_provisional'] for e in entries}
            result['categorias'][f'celda{cell}_{label}'] = {'imagenes': len(entries), 'grupos_provisionales': len(groups)}
            result['imagenes'].extend(entries)
    result['total_imagenes'] = len(result['imagenes'])
    result['listo_para_separacion_independiente'] = all(v['grupos_provisionales'] >= 3 for v in result['categorias'].values())
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--catalog', default=str(Path.home() / 'Downloads' / 'PIEZAS'))
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = audit_catalog(args.catalog)
    path = Path(args.output).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Inventario: {result["total_imagenes"]} imágenes en {path}')
    for category, info in result['categorias'].items():
        print(f'{category}: {info["imagenes"]} imágenes, {info["grupos_provisionales"]} grupos provisionales')
    print(result['advertencia'])


if __name__ == '__main__':
    main()
