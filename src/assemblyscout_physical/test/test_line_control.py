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


def marker_control():
    ctl = LineControl()
    ctl.step(0, reading(True), True, True)
    for tick in range(1, 55):
        ctl.step(tick * .1, reading(True), True, True)
    assert ctl.phase == 'parada'
    return ctl


def test_red_starts_countdown_without_blue_or_odometry():
    ctl = LineControl()
    data = {'marca_estacion_roja': True}
    assert ctl.step(0, data, True, True)[0] > 0
    assert ctl.phase == 'conteo' and ctl.station == 1


def test_obstacle_during_countdown_stops():
    ctl = LineControl()
    ctl.step(0, reading(True), True, True)
    assert ctl.step(.1, reading(), True, True, obstacle=True)[:2] == (0, 0)
    assert ctl.step(.2, reading(), True, True)[:2] == (0, 0)


def test_final_approach_resumes_after_obstacle_clears_without_reset():
    ctl = LineControl(require_marker_odom=True)
    ctl.station = 2
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    ctl.step(.1, reading(), True, True, obstacle='OBSTACULO FRENTE', pose=(0, 0, 0))
    assert ctl.cross_failed and ctl.station == 3
    assert ctl.step(.2, reading(), True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(.3, reading(), True, True, pose=(0, 0, 0), allow_obstacle_resume=True)[0] > 0
    assert not ctl.cross_failed and ctl.station == 3 and ctl.phase == 'conteo'


def test_approach_automatically_resumes_after_image_returns():
    ctl = LineControl(require_marker_odom=True)
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.step(.1, {}, False, True, pose=(0, 0, 0))[0] > 0
    assert not ctl.cross_failed
    assert ctl.step(.2, reading(), True, True, pose=(0, 0, 0), allow_obstacle_resume=True)[0] > 0
    assert ctl.station == 1 and ctl.phase == 'conteo'


def test_no_image_approach_stops_at_limit_or_without_odometry():
    ctl = LineControl(require_marker_odom=True)
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.step(.1, {}, False, True, pose=(0, 0, 0))[0] > 0
    assert ctl.step(.2, {}, False, True, pose=(.11, 0, 0))[:2] == (0, 0)
    ctl = LineControl(require_marker_odom=True)
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.step(.1, {}, False, True, pose=None)[:2] == (0, 0)


def test_no_image_approach_stops_at_obstacle_and_timeout():
    ctl = LineControl(require_marker_odom=True)
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.step(.1, {}, False, True, pose=(0, 0, 0))[0] > 0
    assert ctl.step(.2, {}, False, True, obstacle='OBSTACULO FRENTE', pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(.3, {}, False, True, pose=(0, 0, 0))[:2] == (0, 0)
    ctl = LineControl(require_marker_odom=True)
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    ctl.step(.1, {}, False, True, pose=(0, 0, 0))
    assert ctl.step(3.2, {}, False, True, pose=(0, 0, 0))[:2] == (0, 0)


def test_turn_resumes_after_obstacle_without_losing_orientation():
    ctl = LineControl()
    ctl.station = 3
    ctl.phase = 'giro_final'
    ctl.step(0, {}, True, True, pose=(0, 0, 0))
    assert ctl.step(.1, {}, True, True, obstacle=True, pose=(0, 0, -.3))[:2] == (0, 0)
    assert ctl.step(.2, {}, True, True, pose=(0, 0, -.3), allow_obstacle_resume=True)[:2] == (0, 0)
    assert ctl.step(.3, {}, True, True, pose=(0, 0, -.4), allow_obstacle_resume=True)[1] < 0


def test_final_turn_waits_for_stationary_odometry():
    ctl = LineControl()
    ctl.phase = 'giro_final'
    ctl.station = 3
    assert ctl.step(0, reading(), True, True, pose=(0, 0, 0), base_stopped=False)[:2] == (0, 0)
    assert ctl.step(.1, reading(), True, True, pose=(0, 0, 0), base_stopped=True)[:2] == (0, 0)
    assert ctl.step(.3, reading(), True, True, pose=(0, 0, 0), base_stopped=True)[:2] == (0, 0)
    assert ctl.turn_start is None
    assert ctl.step(.6, reading(), True, True, pose=(0, 0, 0), base_stopped=True)[:2] == (0, 0)
    assert ctl.turn_start is not None
    assert ctl.step(.7, reading(), True, True, pose=(0, 0, -.1), base_stopped=False)[1] < 0


def test_interruption_retains_cause_after_recovery():
    for fresh, enabled, blocked, reason in [
        (False, True, False, 'SIN IMAGEN'),
        (True, False, False, 'PAUSA'),
        (True, True, 'SENSORES SIN DATOS', 'SENSORES SIN DATOS'),
        (True, True, 'OBSTACULO FRENTE', 'OBSTACULO FRENTE'),
    ]:
        ctl = LineControl()
        ctl.step(0, reading(True), True, True)
        ctl.step(.1, reading(), fresh, enabled, blocked)
        v, w, label = ctl.step(.2, reading(), True, True)
        assert (v, w) == (0, 0) and reason in label


def test_image_loss_waits_and_resumes_countdown_only_on_request():
    ctl = LineControl()
    ctl.step(0, reading(True), True, True)
    ctl.step(.1, reading(), True, True)
    elapsed = ctl.elapsed
    assert ctl.step(.2, {}, False, True)[:2] == (0, 0)
    assert ctl.step(5, reading(), True, True)[:2] == (0, 0)
    assert ctl.elapsed == elapsed
    assert ctl.resume_image_interruption()
    assert ctl.step(5.1, reading(), True, True)[0] > 0
    assert ctl.elapsed == elapsed
    ctl.step(5.2, reading(), True, True, 'OBSTACULO FRENTE')
    assert not ctl.resume_image_interruption()


def test_station_waits_for_manual_resume():
    ctl = marker_control()
    for t in range(1, 101):
        assert ctl.step(.5+t*.1, reading(True), True, True, pose=(.12, 0, 0))[:2] == (0, 0)
    assert ctl.phase == 'parada'
    assert ctl.resume_station() and ctl.phase == 'ruta'
    for t in range(101, 115):
        ctl.step(.5+t*.1, reading(True), True, True, pose=(.12, 0, 0))
    assert ctl.station == 1
    ctl.station = 2
    ctl.phase = 'parada'
    assert ctl.resume_station() and ctl.phase == 'ruta'


def test_marker_rearm_requires_clear_and_odometry_distance():
    ctl = LineControl(require_marker_odom=True, delays=(.2, 3))
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    for tick in range(1, 10):
        ctl.step(tick*.1, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.phase == 'parada' and ctl.station == 1
    ctl.resume_station()
    for tick in range(10, 30):
        ctl.step(tick*.1, reading(False), True, True, pose=(.02, 0, 0))
    assert not ctl.marker_ready
    ctl.step(3.1, reading(True), True, True, pose=(.02, 0, 0))
    assert ctl.station == 1
    for tick in range(32, 48):
        ctl.step(tick*.1, reading(False), True, True, pose=(.13, 0, 0))
    ctl.step(4.9, reading(True), True, True, pose=(.13, 0, 0))
    assert ctl.station == 2 and ctl.phase == 'conteo'


def test_second_station_advances_then_stops_before_inspection():
    ctl = LineControl(delays=(.5, 3.0))
    ctl.station = 1
    assert ctl.step(0, reading(True), True, True)[0] > 0
    assert ctl.station == 2 and ctl.phase == 'conteo'
    for tick in range(1, 30):
        assert ctl.step(tick * .1, reading(), True, True)[0] > 0
    assert ctl.step(3.1, reading(), True, True)[:2] == (0, 0)
    assert ctl.phase == 'parada'


def test_second_station_stops_for_obstacle_during_approach():
    ctl = LineControl()
    ctl.station = 1
    ctl.step(0, reading(True), True, True)
    assert ctl.step(.1, reading(), True, True, obstacle=True)[:2] == (0, 0)
    assert ctl.cross_failed


def test_marker_rearms_when_blue_temporarily_disappears_after_station():
    ctl = LineControl(require_marker_odom=True)
    ctl.station = 2
    ctl.marker_ready = False
    ctl.marker_accepted_pose = (0, 0, 0)
    for tick in range(13):
        ctl.step(tick * .1, {}, True, True, pose=(.13, 0, 0))
    assert ctl.marker_ready
    ctl.step(1.4, reading(True), True, True, pose=(.13, 0, 0))
    assert ctl.station == 3 and ctl.phase == 'conteo'


def test_marker_never_rearms_during_red_countdown():
    ctl = LineControl(delays=(3.0, 3.0))
    ctl.step(0, reading(True), True, True)
    for tick in range(1, 20):
        ctl.step(tick*.1, reading(False), True, True)
    assert ctl.phase == 'conteo'
    assert not ctl.marker_ready
    ctl.step(2.0, reading(True), True, True)
    assert ctl.station == 1


def test_restart_requires_finish_and_does_not_recount_previous_marker():
    ctl = LineControl(require_marker_odom=True)
    ctl.station = 2
    assert not ctl.restart_after_finish((0, 0, 0))
    assert ctl.station == 2
    ctl.phase = 'fin'
    assert not ctl.restart_after_finish(None)
    assert ctl.restart_after_finish((1, 2, 0))
    assert ctl.station == 0 and ctl.phase == 'ruta' and not ctl.marker_ready
    ctl.step(0, reading(True), True, True, pose=(1, 2, 0))
    for tick in range(1, 13):
        ctl.step(tick*.1, reading(False), True, True, pose=(1.02, 2, 0))
    assert not ctl.marker_ready and ctl.station == 0
    ctl.step(1.3, reading(False), True, True, pose=(1.13, 2, 0))
    assert ctl.marker_ready
    ctl.step(1.4, reading(True), True, True, pose=(1.13, 2, 0))
    assert ctl.station == 1


def test_third_marker_turns_in_place_and_stops_at_90():
    ctl = LineControl(turn_direction=-1, final_delay=5.0)
    ctl.station = 2
    assert ctl.step(0, reading(True), True, True, pose=(0, 0, 0))[0] > 0
    assert ctl.phase == 'conteo'
    for tick in range(1, 50):
        assert ctl.step(tick*.1, reading(True), True, True, pose=(0, 0, 0))[0] > 0
    assert ctl.step(5.1, reading(True), True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.phase == 'giro_final' and ctl.station == 3
    assert ctl.step(5.2, reading(True), True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(5.3, reading(True), True, True, pose=(0, 0, -.4)) == (0, -.22, 'GIRANDO 90 GRADOS')
    assert ctl.step(5.4, reading(True), True, True, pose=(0, 0, -1.56))[:2] == (0, 0)
    assert ctl.phase == 'fin'


def test_final_turn_stops_if_orientation_lost_or_wrong_way():
    for bad_pose in (None, (0, 0, .2), (.09, 0, 0)):
        ctl = LineControl(final_delay=5.0)
        ctl.station = 2
        ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
        for tick in range(1, 52):
            ctl.step(tick*.1, reading(True), True, True, pose=(0, 0, 0))
        ctl.step(5.2, reading(True), True, True, pose=(0, 0, 0))
        assert ctl.step(5.3, reading(True), True, True, pose=bad_pose)[:2] == (0, 0)
        assert ctl.turn_failed


def test_final_marker_continues_without_tape_then_turns():
    ctl = LineControl(require_marker_odom=True, final_delay=5.0)
    ctl.station = 2
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    for tick in range(1, 50):
        assert ctl.step(tick*.1, {}, True, True, pose=(0.001*tick, 0, 0))[0] > 0
    assert ctl.step(5.1, {}, True, True, pose=(.05, 0, 0))[:2] == (0, 0)
    assert ctl.phase == 'giro_final'
    ctl.step(5.2, {}, True, True, pose=(.05, 0, 0))
    assert ctl.step(5.3, {}, True, True, pose=(.05, 0, -.1))[1] < 0


def test_final_default_runs_18_seconds_with_matching_distance_guard():
    ctl = LineControl(require_marker_odom=True)
    ctl.station = 2
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    for tick in range(1, 180):
        assert ctl.step(tick * .1, {}, True, True, pose=(tick * .002, 0, 0))[0] > 0
    assert ctl.step(18.1, {}, True, True, pose=(.362, 0, 0))[:2] == (0, 0)
    assert ctl.phase == 'giro_final'


def test_final_approach_follows_for_five_seconds_then_holds_heading():
    ctl = LineControl(require_marker_odom=True)
    ctl.station = 2
    assert ctl.step(0, reading(True, offset=.5), True, True, pose=(0, 0, .4))[1] < 0
    for tick in range(1, 50):
        assert ctl.step(tick*.1, reading(offset=.5), True, True, pose=(tick*.002, 0, .4))[1] < 0
    for tick in range(50, 53):
        ctl.step(tick*.1, reading(offset=.5), True, True, pose=(tick*.002, 0, .4))
    assert ctl.final_locked_yaw == .4
    for tick in range(53, 180):
        blue = reading(offset=(-1 if tick % 2 else 1) * .8)
        blue['angulo_linea'] = .9
        assert ctl.step(tick*.1, blue, True, True, pose=(tick*.002, 0, .4))[1] == 0
    assert ctl.step(18.1, reading(), True, True, pose=(.362, 0, .4))[:2] == (0, 0)
    assert ctl.phase == 'giro_final'
    for tick in range(182, 188):
        assert ctl.step(tick*.1, reading(offset=.8), True, True,
                        pose=(.362, 0, .4), base_stopped=False)[:2] == (0, 0)
        assert ctl.phase == 'giro_final'


def test_locked_heading_corrects_drift_without_following_blue():
    ctl = LineControl(require_marker_odom=True)
    ctl.station = 2
    ctl.step(0, reading(True), True, True, pose=(0, 0, .2))
    for tick in range(1, 52):
        ctl.step(tick*.1, reading(), True, True, pose=(tick*.002, 0, .2))
    blue = reading(offset=-.8)
    blue['angulo_linea'] = -.8
    assert ctl.step(5.2, blue, True, True, pose=(.104, 0, .25))[1] < 0


def test_final_marker_without_tape_stops_when_odometry_lost():
    ctl = LineControl(require_marker_odom=True)
    ctl.station = 2
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.step(.1, {}, True, True, pose=None)[:2] == (0, 0)
    assert ctl.cross_failed


def test_final_distance_limit_stops_then_turns_without_route():
    ctl = LineControl(require_marker_odom=True, final_delay=5.0)
    ctl.station = 2
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.step(.1, {}, True, True, pose=(.15, 0, 0))[:2] == (0, 0)
    assert ctl.phase == 'giro_final' and not ctl.cross_failed
    assert ctl.step(.2, {}, True, True, pose=(.15, 0, 0))[:2] == (0, 0)
    assert ctl.step(.3, {}, True, True, pose=(.15, 0, -.1))[1] < 0
    assert ctl.step(.4, {}, True, True, pose=(.15, 0, -1.56))[:2] == (0, 0)
    assert ctl.phase == 'fin'


def test_final_distance_limit_does_not_bypass_obstacle():
    ctl = LineControl(require_marker_odom=True, final_delay=5.0)
    ctl.station = 2
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.step(.1, {}, True, True, obstacle=True, pose=(.15, 0, 0))[:2] == (0, 0)
    assert ctl.phase == 'conteo' and ctl.cross_failed


def armed():
    ctl = LineControl()
    for i in range(6):
        ctl.step(i*.1, reading(), True, True, pose=(0, 0, 0))
    return ctl


def test_fan_has_no_forward_motion_and_reverses_at_limit():
    ctl = armed()
    assert ctl.step(.6, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(1.1, {}, True, True, pose=(0, 0, 0))[:2] == (0, .16)
    assert ctl.step(1.2, {}, True, True, pose=(0, 0, .30))[1] < 0
    assert ctl.step(1.3, {}, True, True, pose=(0, 0, -.30))[1] > 0
    assert ctl.step(1.4, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(1.5, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)


def test_short_search_allowed_when_leaving_station_without_near_line():
    ctl = LineControl()
    ctl.station = 2
    ctl.phase = 'parada'
    assert ctl.resume_station()
    assert ctl.step(0, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    v, w, _ = ctl.step(.5, {}, True, True, pose=(0, 0, 0))
    assert v == 0 and 0 < abs(w) <= .16


def test_missing_line_search_retries_bounded_around_same_origin():
    ctl = LineControl()
    ctl.step(0, {}, True, True, pose=(0, 0, 0))
    assert ctl.step(.5, {}, True, True, pose=(0, 0, 0))[1] > 0
    ctl.step(.6, {}, True, True, pose=(0, 0, .30))
    ctl.step(.7, {}, True, True, pose=(0, 0, -.30))
    ctl.step(.8, {}, True, True, pose=(0, 0, 0))
    assert ctl.step(1.0, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(1.9, {}, True, True, pose=(0, 0, 0))[1] < 0
    assert ctl.search_attempts == 2 and ctl.search_anchor == (0, 0, 0)


def test_missing_line_does_not_search_with_unknown_clearance():
    ctl = LineControl()
    ctl.step(0, {}, True, True, pose=(0, 0, 0), search_clear=False)
    assert ctl.step(.5, {}, True, True, pose=(0, 0, 0), search_clear=False)[:2] == (0, 0)
    assert ctl.search_attempts == 0


def test_default_speed():
    assert LineControl().step(0, reading(), True, True)[0] == .037


def test_final_marker_seen_during_search_aligns_before_counting():
    ctl = armed()
    ctl.station = 2
    ctl.step(.6, {}, True, True, pose=(0, 0, 0))
    ctl.step(1.1, {}, True, True, pose=(0, 0, 0))
    assert ctl.step(1.2, reading(True), True, True, pose=(0, 0, .13))[:2] == (0, 0)
    assert ctl.station == 2
    v, w, _ = ctl.step(1.3, {}, True, True, pose=(0, 0, .13))
    assert v == 0 and w < 0
    ctl.step(1.4, {}, True, True, pose=(0, 0, 0))
    assert ctl.station == 3 and ctl.phase == 'conteo'


def test_final_marker_alignment_cannot_spin_indefinitely():
    ctl = armed()
    ctl.station = 2
    ctl.step(.6, {}, True, True, pose=(0, 0, 0))
    ctl.step(1.1, {}, True, True, pose=(0, 0, 0))
    ctl.step(1.2, reading(True), True, True, pose=(0, 0, .13))
    assert ctl.step(9.3, {}, True, True, pose=(0, 0, .13))[:2] == (0, 0)
    assert ctl.station == 2


def test_fan_timeout_and_missing_odom_stop():
    for pose in (None, (0, 0, float('nan'))):
        assert armed().step(.6, {}, True, True, pose=pose)[:2] == (0, 0)
    ctl = armed()
    ctl.step(.6, {}, True, True, pose=(0, 0, 0))
    ctl.step(1.1, {}, True, True, pose=(0, 0, 0))
    assert ctl.step(11.2, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(12, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)


def test_brief_loss_stops_then_recovers_without_fan():
    ctl = armed()
    assert ctl.step(.6, {}, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.step(.7, reading(), True, True, pose=(0, 0, 0))[0] > 0
    assert ctl.search is None


def test_noisy_line_does_not_instantly_reverse_steering():
    ctl = LineControl()
    for i in range(10):
        ctl.step(i*.1, reading(offset=.4), True, True)
    assert ctl.step(1, reading(offset=-.4), True, True)[1] < 0


def test_steering_reversal_uses_speed_scaled_historical_rate():
    ctl = LineControl(speed=.028)
    ctl.last_turn = .15
    ctl.filtered_offset = .8
    ctl.filtered_heading = 0.0
    ctl.last_time = 0.0
    v, turn, _ = ctl.step(.1, reading(offset=.8), True, True)
    assert v > 0
    assert turn >= .15 - .60 * .55 * .1 - 1e-9


def test_final_candidate_temporarily_slows_without_stopping():
    ctl = LineControl()
    ctl.station = 2
    data = reading()
    data['marca_candidata'] = True
    velocity, _, _ = ctl.step(0, data, True, True)
    assert 0 < velocity <= .026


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


def test_sharp_curve_slows_without_stalling_and_follows_curve_direction():
    straight = LineControl().step(0, reading(), True, True)[0]
    data = reading(offset=-.115)
    data['angulo_linea'] = .458
    ctl = LineControl()
    for tick in range(10):
        velocity, turn, _ = ctl.step(tick * .1, data, True, True)
    assert straight * .65 <= velocity < straight
    assert turn < 0  # curva hacia la derecha como en la imagen física


def test_curve_loss_never_continues_forward():
    ctl = armed()
    assert ctl.step(.6, {}, True, True, pose=(0, 0, 0))[0] == 0
    assert ctl.step(1.1, {}, True, True, pose=(0, 0, 0))[0] == 0


def test_candidate_stops_until_confirmed_and_enters_station_protocol():
    ctl = LineControl(require_marker_odom=True)
    candidate = dict(reading(), marca_candidata=True)
    assert ctl.step(0.0, candidate, True, True, pose=(0, 0, 0))[:2] == (0, 0)
    assert ctl.station == 0 and ctl.phase == 'ruta'
    confirmed = dict(reading(True), marca_candidata=True)
    ctl.step(.6, confirmed, True, True, pose=(0, 0, 0))
    assert ctl.station == 1 and ctl.phase == 'conteo'


def test_rejected_candidate_allows_route_to_continue():
    ctl = LineControl()
    assert ctl.step(0, dict(reading(), marca_candidata=True), True, True)[:2] == (0, 0)
    assert ctl.step(.1, reading(), True, True)[0] > 0


def test_steering_is_less_sharp_at_default_speed():
    ctl = LineControl(speed=.04)
    for n in range(20):
        _, turn, _ = ctl.step(n*.1, reading(offset=.5), True, True)
    assert abs(turn + .11) < 1e-8
    assert ctl.speed == .04


def test_manual_recovery_requires_fresh_data_and_clear_sensors():
    ctl = LineControl(require_marker_odom=True)
    ctl.cross_failed, ctl.cross_reason = True, 'SIN ODOMETRIA'
    assert not ctl.recover_telemetry_interruption(False, (0, 0, 0), True)
    assert not ctl.recover_telemetry_interruption(True, None, True)
    assert not ctl.recover_telemetry_interruption(True, (0, 0, 0), False)
    assert ctl.cross_failed
    assert ctl.recover_telemetry_interruption(True, (0, 0, 0), True)
    assert not ctl.cross_failed


def test_manual_recovery_does_not_clear_obstacle_or_reset_station():
    ctl = LineControl(require_marker_odom=True)
    ctl.station, ctl.phase = 1, 'conteo'
    ctl.cross_failed, ctl.cross_reason = True, 'OBSTACULO FRENTE'
    assert not ctl.recover_telemetry_interruption(True, (0, 0, 0), True)
    assert ctl.station == 1 and ctl.phase == 'conteo'


def test_marker_still_requires_odometry_before_confirming():
    ctl = LineControl(require_marker_odom=True)
    assert ctl.step(0, reading(True), True, True, pose=None)[:2] == (0, 0)
    assert ctl.station == 0 and ctl.phase == 'ruta'


def test_first_station_countdown_completes_if_odometry_briefly_disappears():
    ctl = LineControl(require_marker_odom=True)
    ctl.step(0, reading(True), True, True, pose=(0, 0, 0))
    assert ctl.station == 1 and ctl.phase == 'conteo'
    for i in range(1, 18):
        ctl.step(i * .1, reading(), True, True, pose=None)
    assert ctl.phase == 'parada' and ctl.station == 1
