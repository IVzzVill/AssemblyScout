"""Receptor de fotos para la computadora; archivo y token fuera del repositorio."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import tempfile

NAME = re.compile(r'inspeccion_celda[12]_[A-Za-z0-9_-]+\.png\Z')
LIMIT = 20 * 1024 * 1024


def handler_for(directory, token):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if not hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + token):
                self.send_error(403)
                return
            name = self.path.lstrip('/')
            if not NAME.fullmatch(name):
                self.send_error(400)
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= LIMIT:
                    self.send_error(413)
                    return
                self.connection.settimeout(10)
                data = self.rfile.read(length)
                if len(data) != length or not data.startswith(b'\x89PNG\r\n\x1a\n'):
                    self.send_error(400)
                    return
                with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
                    name_temp = temp.name
                    try:
                        temp.write(data)
                        temp.flush()
                        os.fsync(temp.fileno())
                        os.replace(name_temp, directory / name)
                    finally:
                        if os.path.exists(name_temp):
                            os.unlink(name_temp)
                self.send_response(201)
                self.end_headers()
                print(f'Foto recibida: {directory / name}', flush=True)
            except (OSError, ValueError):
                self.send_error(500)

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', required=True)
    parser.add_argument('--token-file', required=True)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--bind', default='127.0.0.1')
    args = parser.parse_args()
    directory = Path(args.directory).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    token = Path(args.token_file).expanduser().read_text(encoding='utf-8').strip()
    if len(token) < 32:
        raise ValueError('Token demasiado corto')
    print(f'Receptor activo en puerto {args.port}; fotos en {directory}', flush=True)
    ThreadingHTTPServer((args.bind, args.port), handler_for(directory, token)).serve_forever()


if __name__ == '__main__':
    main()
