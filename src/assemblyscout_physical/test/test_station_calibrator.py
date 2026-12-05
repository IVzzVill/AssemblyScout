from assemblyscout_physical.station_calibrator import ready


def test_requires_stopped_cell_and_recent_data():
    status = {'calibracion': True, 'habilitado': True, 'fase': 'parada', 'celda': 1,
              'bloqueo': False, 'imagen_reciente': True, 'velocidad': 0, 'giro': 0}
    assert ready(status, .1, .2)
    assert not ready(status, 1.1, .2)
    assert not ready({**status, 'bloqueo': 'OBSTACULO FRENTE'}, .1, .2)
    assert not ready({**status, 'fase': 'ruta'}, .1, .2)
    assert not ready({**status, 'celda': 3}, .1, .2)
