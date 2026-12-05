import math
from assemblyscout_physical.station_arm import HomeSequence, StationArm, capture_due, cell1_offsets


def test_pose_offsets_match_selected_angles():
    offsets = cell1_offsets()
    assert math.degrees(offsets['turret']) == -80
    assert round(math.degrees(offsets['shoulder'])) == -30
    assert round(math.degrees(offsets['elbow'])) == -20


def test_pose_only_once_when_stopped_and_connected():
    arm = StationArm()
    assert arm.should_send(True, True, 'parada', 1, False, True, True)
    for args in [(False, True, 'parada', 1, False, True, True),
                 (True, True, 'ruta', 1, False, True, True),
                 (True, True, 'parada', 3, False, True, True),
                 (True, True, 'parada', 1, 'OBSTACULO', True, True),
                 (True, True, 'parada', 1, False, False, True),
                 (True, True, 'parada', 1, False, True, False)]:
        assert not arm.should_send(*args)
    assert arm.should_send(True, True, 'parada', 2, False, True, True)
    arm.sent = True
    assert not arm.should_send(True, True, 'parada', 1, False, True, True)


def test_home_sequence_order_waits_and_safety_gate():
    seq = HomeSequence()
    assert seq.next_joint(0, False) is None
    assert seq.next_joint(0, True) == 'turret'
    assert seq.next_joint(6.9, True) is None
    assert seq.next_joint(7, False) is None
    assert seq.next_joint(8, True) == 'shoulder'
    assert seq.next_joint(10.9, True) is None
    assert seq.next_joint(11, True) == 'elbow'
    assert not seq.ready(13.9)
    assert seq.ready(14)
    assert seq.next_joint(15, True) is None


def test_capture_waits_8_seconds_and_attempts_only_once():
    assert not capture_due(107.9, 100, True, False, True)
    assert capture_due(108, 100, True, False, True)
    assert not capture_due(108, 100, True, True, True)
    assert not capture_due(108, 100, True, False, False)
    assert not capture_due(108, None, False, False, True)
