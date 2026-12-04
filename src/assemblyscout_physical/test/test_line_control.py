from assemblyscout_physical.line_control import LineControl


def reading(red=False, offset=0):
    return dict(ruta_negra=True, confianza_ruta=0.9, franja_cercana=0,
                desviacion=offset, angulo_linea=0, marca_estacion_roja=red)


def test_stops_for_missing_line_image_pause_or_obstacle():
    for data, fresh, enabled, blocked in [({}, True, True, False),
        (reading(), False, True, False), (reading(), True, False, False),
        (reading(), True, True, True), (reading(offset=float('nan')), True, True, False)]:
        assert LineControl().step(1, data, fresh, enabled, blocked)[:2] == (0, 0)


def test_turns_toward_line():
    assert LineControl().step(0, reading(offset=-0.5), True, True)[1] > 0
    assert LineControl().step(0, reading(offset=0.5), True, True)[1] < 0


def test_two_stations_and_persistent_red_not_counted_twice():
    ctl = LineControl(delays=(0.4, 0.3), dwell=0.3)
    for tick in range(25):
        ctl.step(tick * 0.1, reading(True), True, True)
    assert ctl.station == 1 and ctl.phase == 'ruta'
    for tick in range(25, 40):
        ctl.step(tick * 0.1, reading(), True, True)
    for tick in range(40, 55):
        ctl.step(tick * 0.1, reading(True), True, True)
    assert ctl.station == 2 and ctl.phase == 'fin'
    assert ctl.step(6, reading(), True, True)[:2] == (0, 0)


def test_countdown_pauses_on_loss_of_line():
    ctl = LineControl()
    for tick in range(10):
        ctl.step(tick * 0.1, reading(True), True, True)
    elapsed = ctl.elapsed
    for tick in range(10, 100):
        assert ctl.step(tick * 0.1, {}, True, True)[:2] == (0, 0)
    assert ctl.elapsed == elapsed and ctl.phase == 'conteo'


def armed():
    ctl = LineControl()
    for i in range(6):
        ctl.step(i*.1, reading(), True, True, pose=(0, 0, 0))
    return ctl


def test_fan_has_no_forward_motion_and_reverses_at_limit():
    ctl = armed()
    assert ctl.step(.6, {}, True, True, pose=(0, 0, 0))[:2] == (0, .2)
    assert ctl.step(.7, {}, True, True, pose=(0, 0, .30))[1] < 0
    assert ctl.step(.8, {}, True, True, pose=(0, 0, -.30))[1] > 0
    assert ctl.step(.9, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(1, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)


def test_fan_timeout_and_missing_odom_stop():
    for pose in (None, (0, 0, float('nan'))):
        assert armed().step(.6, {}, True, True, pose=pose)[:2] == (0, 0)
    ctl = armed()
    ctl.step(.6, {}, True, True, pose=(0, 0, 0))
    assert ctl.step(9, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(10, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)


def test_fan_cancelled_by_obstacle_and_recovers_visible_line():
    ctl = armed()
    ctl.step(.6, {}, True, True, pose=(0, 0, 0))
    assert ctl.step(.7, reading(), True, True, pose=(0, 0, .1))[0] > 0
    assert ctl.step(.8, {}, True, True, True, pose=(0, 0, .1))[:2] == (0, 0)
    assert ctl.step(.9, {}, True, True, pose=(0, 0, .1))[:2] == (0, 0)


def test_curves_slow_down_and_distant_line_does_not_start_motion():
    data = reading(offset=.2)
    data['angulo_linea'] = .8
    assert LineControl().step(0, data, True, True)[0] < LineControl().step(0, reading(), True, True)[0]
    data['franja_cercana'] = 1
    v, w, _ = LineControl().step(0, data, True, True)
    assert v == 0 and w == 0
