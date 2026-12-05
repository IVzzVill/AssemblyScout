import json
from http.server import ThreadingHTTPServer
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from assemblyscout_physical.photo_transfer import pending_files, read_config, write_delivered
from assemblyscout_physical.photo_receiver import handler_for


def test_pending_and_persisted_receipts(tmp_path):
    first = tmp_path / 'inspeccion_celda1_foo.png'
    second = tmp_path / 'inspeccion_celda2_bar.png'
    first.touch()
    second.touch()
    (tmp_path / 'otra.png').touch()
    assert pending_files(tmp_path, set()) == [first, second]
    log = tmp_path / 'config' / 'sent.json'
    write_delivered(log, {first.name})
    assert pending_files(tmp_path, set(json.loads(log.read_text()))) == [second]


def test_config_rejects_invalid_destination(tmp_path):
    path = tmp_path / 'config.json'
    path.write_text(json.dumps({'host': 'bad/host', 'port': 8765, 'token': 'x'*40}))
    with pytest.raises(ValueError):
        read_config(path)


def test_receiver_accepts_authenticated_image_and_rejects_wrong_token(tmp_path):
    token = 'a' * 64
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(tmp_path, token))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f'http://127.0.0.1:{server.server_port}/inspeccion_celda1_2026_abc.png'
        data = b'\x89PNG\r\n\x1a\nimage'
        with pytest.raises(HTTPError) as error:
            urlopen(Request(url, data=data, headers={'Authorization': 'Bearer wrong'}))
        assert error.value.code == 403
        with urlopen(Request(url, data=data, headers={'Authorization': 'Bearer ' + token})) as response:
            assert response.status == 201
        assert (tmp_path / 'inspeccion_celda1_2026_abc.png').read_bytes() == data
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
