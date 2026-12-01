from math import pi

from assemblyscout_autonomy.mission_controller import escape_turn_direction
from assemblyscout_autonomy.route import MISSION_ROUTE, wrap_angle


def test_route_visits_both_stations_then_finishes():
    stations = [point.inspection_station for point in MISSION_ROUTE if point.inspection_station]
    assert stations == [1, 2]
    assert MISSION_ROUTE[0].name == 'inicio'
    assert MISSION_ROUTE[-1].name == 'fin'


def test_inspection_stops_keep_route_orientation_for_the_right_turn():
    station_points = [point for point in MISSION_ROUTE if point.inspection_station]
    assert all(point.yaw is not None for point in station_points)


def test_wrap_angle_handles_turn_at_pi_boundary():
    assert wrap_angle(3.0 * pi) == -pi


def test_escape_turn_prefers_the_side_with_more_space():
    assert escape_turn_direction(0.05, 0.04, 0.20) == -1.0
    assert escape_turn_direction(0.05, 0.20, 0.04) == 1.0
    assert escape_turn_direction(0.05, 0.10, 0.10, -1.0) == -1.0
