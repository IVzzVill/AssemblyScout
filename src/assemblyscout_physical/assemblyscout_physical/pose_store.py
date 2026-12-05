"""Poses físicas locales; no son mediciones de posición de los servos."""
import json
import math
import os
from pathlib import Path
import tempfile

JOINTS = ('turret', 'shoulder', 'elbow')
DEFAULTS = {'1': {'turret': 10.0, 'shoulder': 90.0, 'elbow': 160.0},
            '2': {'turret': 10.0, 'shoulder': 90.0, 'elbow': 160.0}}


def default_path():
    return Path.home() / '.config' / 'assemblyscout' / 'inspection_poses.json'


def validate_pose(pose):
    if not isinstance(pose, dict) or set(pose) != set(JOINTS):
        raise ValueError('La pose requiere torreta, hombro y codo.')
    for joint in JOINTS:
        value = pose[joint]
        minimum = 10 if joint == 'turret' else 20
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not minimum <= value <= 180:
            raise ValueError(f'Angulo invalido: {joint}')
    return {joint: float(pose[joint]) for joint in JOINTS}


def load_poses(path=None):
    path = Path(path) if path is not None else default_path()
    if not path.exists():
        return {key: value.copy() for key, value in DEFAULTS.items()}
    with path.open(encoding='utf-8') as stream:
        data = json.load(stream)
    if not isinstance(data, dict) or set(data) != {'1', '2'}:
        raise ValueError('Archivo de poses invalido: se requieren las dos celdas.')
    return {key: validate_pose(value) for key, value in data.items()}


def save_pose(station, pose, path=None):
    if station not in (1, 2):
        raise ValueError('Celda invalida')
    path = Path(path) if path is not None else default_path()
    poses = load_poses(path)
    poses[str(station)] = validate_pose(pose)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            json.dump(poses, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
