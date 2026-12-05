from assemblyscout_physical.physical_evasion import PhysicalEvasion


def test_bounded_right_avoidance_and_route_recovery():
    ev = PhysicalEvasion()
    assert ev.step(0, (0, 0, 0), .08, .4, True)[:2] == (0, 0)
    assert ev.step(.2, (0, 0, -.05), .08, .4, True)[1] < 0
    assert ev.step(.5, (0, 0, -.25), .20, .4, True)[:2] == (0, 0)
    assert ev.step(.7, (.02, 0, -.25), .20, .4, True)[0] > 0
    assert ev.step(1, (.13, 0, -.25), .20, .4, True)[:2] == (0, 0)
    assert ev.step(1.2, (.13, 0, -.2), .20, .4, True)[1] > 0
    assert ev.step(1.4, (.13, 0, -.02), .20, .4, True)[:2] == (0, 0)
    assert ev.step(1.5, (.13, 0, -.02), .20, .4, True)[:2] == (0, 0)
    assert not ev.active


def test_blocked_side_sensor_and_missing_odom_stop():
    ev = PhysicalEvasion()
    assert ev.step(0, (0, 0, 0), .08, .08, True)[:2] == (0, 0)
    assert ev.phase == 'blocked'
    assert ev.step(1, (0, 0, 0), 1, 1, True)[:2] == (0, 0)
    ev = PhysicalEvasion()
    assert ev.step(0, None, .08, .4, True)[:2] == (0, 0)
    assert ev.phase == 'blocked'


def test_obstacle_and_stall_never_continue():
    ev = PhysicalEvasion()
    ev.step(0, (0, 0, 0), .08, .4, True)
    assert ev.step(.2, (0, 0, -.05), .08, .08, True)[:2] == (0, 0)
    assert ev.phase == 'blocked'


def test_front_obstacle_can_initiate_right_turn_when_side_clear():
    ev = PhysicalEvasion()
    assert ev.step(0, (0, 0, 0), .065, .3, True)[:2] == (0, 0)
    assert ev.step(.1, (0, 0, 0), .065, .3, True)[1] < 0


def test_unknown_right_sensor_never_authorizes_turn():
    ev = PhysicalEvasion()
    assert ev.step(0, (0, 0, 0), .065, 8.19, True)[:2] == (0, 0)
    assert ev.phase == 'blocked'


def test_transient_block_recovers_without_restarting_mission():
    ev = PhysicalEvasion()
    ev.fail('EVASION: OBSTACULO EN DESVIO')
    assert ev.step(0, (0, 0, 0), .3, .3, True)[:2] == (0, 0)
    assert not ev.active


def test_recovery_does_not_assume_out_of_range_or_obstacle_is_clear():
    for front, right, visible, pose in [(8.19, 8.19, True, (0, 0, 0)),
                                       (.08, .3, True, (0, 0, 0)),
                                       (.3, .3, False, (0, 0, 0)),
                                       (.3, .3, True, None)]:
        ev = PhysicalEvasion()
        ev.fail('EVASION: OBSTACULO EN DESVIO')
        ev.step(0, pose, front, right, visible)
        ev.step(2, pose, front, right, visible)
        assert ev.active


def test_reacquire_search_is_bounded_and_stops_without_line():
    ev = PhysicalEvasion()
    ev.step(0, (0, 0, 0), .08, .4, True)
    ev.step(.5, (0, 0, -.25), .20, .4, True)
    ev.step(1, (.13, 0, -.25), .20, .4, True)
    ev.step(1.4, (.13, 0, -.02), .20, .4, False)
    assert ev.step(1.5, (.13, 0, 0), .20, .4, False)[1] > 0
    assert ev.step(2, (.13, 0, .25), .20, .4, False)[1] < 0
    assert ev.step(3, (.13, 0, -.25), .20, .4, False)[1] > 0
    assert ev.step(4, (.13, 0, 0), .20, .4, False)[:2] == (0, 0)
    assert ev.phase == 'blocked'
    ev = PhysicalEvasion()
    ev.step(0, (0, 0, 0), .08, .4, True)
    assert ev.step(4.1, (0, 0, 0), .08, .4, True)[:2] == (0, 0)
    assert ev.phase == 'blocked'
