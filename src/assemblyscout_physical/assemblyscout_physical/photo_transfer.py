"""Envía en segundo plano fotos de inspección pendientes al receptor local."""
import json
import os
from pathlib import Path
import tempfile
from urllib.request import Request, urlopen

import rclpy
from rclpy.node import Node


def read_config(path):
    with path.open(encoding='utf-8') as file:
        config = json.load(file)
    host, port, token = config['host'], config['port'], config['token']
    if (not isinstance(host, str) or not host or not all(c.isalnum() or c in '.-_' for c in host)
            or not isinstance(port, int) or not 1 <= port <= 65535
            or not isinstance(token, str) or len(token) < 32):
        raise ValueError('Configuración de receptor inválida')
    return host, port, token


def pending_files(directory, delivered):
    return sorted(p for p in directory.glob('inspeccion_celda[12]_*.png')
                  if p.is_file() and p.name not in delivered)


def write_delivered(path, names):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as file:
            temp = Path(file.name)
            json.dump(sorted(names), file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


class PhotoTransfer(Node):
    def __init__(self):
        super().__init__('physical_photo_transfer')
        self.directory = Path.home() / 'Downloads'
        self.config = Path.home() / '.config' / 'assemblyscout' / 'photo_transfer.json'
        self.sent_file = self.config.with_name('photos_sent.json')
        try:
            self.sent = set(json.loads(self.sent_file.read_text(encoding='utf-8')))
        except FileNotFoundError:
            self.sent = set()
        except (OSError, ValueError, TypeError) as error:
            self.get_logger().error(f'No se pudo leer el registro de envíos: {error}')
            self.sent = None
        self.create_timer(5.0, self.transfer_one)

    def transfer_one(self):
        if self.sent is None:
            return
        try:
            host, port, token = read_config(self.config)
            pending = pending_files(self.directory, self.sent)
            if not pending:
                return
            path = pending[0]
            data = path.read_bytes()
            if len(data) > 20 * 1024 * 1024:
                raise ValueError('Foto supera 20 MB')
            request = Request(f'http://{host}:{port}/{path.name}', data=data, method='POST',
                              headers={'Authorization': 'Bearer ' + token,
                                       'Content-Type': 'image/png'})
            with urlopen(request, timeout=8) as response:
                if response.status != 201:
                    raise ValueError(f'Receptor respondió {response.status}')
            updated = self.sent | {path.name}
            write_delivered(self.sent_file, updated)
            self.sent = updated
            self.get_logger().info(f'Foto enviada a computadora: {path.name}')
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.get_logger().warning(f'Envío de foto pendiente: {error}')


def main(args=None):
    rclpy.init(args=args)
    node = PhotoTransfer()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
