import json

import pytest

from assemblyscout_hardware.protocol import arm_position_line, command_line, parse_state
from assemblyscout_hardware.esp32_bridge import Esp32Bridge


def test_command_line_is_one_json_line():
    line = command_line(0.12, -0.3, 7)
    assert line.endswith('\n')
    assert json.loads(line) == {
        'type': 'cmd_vel', 'linear_mps': 0.12,
        'angular_radps': -0.3, 'sequence': 7,
    }


def test_arm_command_uses_one_named_safe_joint():
    line = arm_position_line('turret', 90.0, 8)
    assert json.loads(line) == {
        'type': 'arm_position', 'joint': 'turret', 'degrees': 90.0,
        'sequence': 8,
    }


def test_arm_command_rejects_unsafe_angle():
    with pytest.raises(ValueError):
        arm_position_line('elbow', 181.0, 1)


def test_arm_allows_confirmed_station_angle():
    assert json.loads(arm_position_line('turret', 170.0, 1))['degrees'] == 170.0
    assert json.loads(arm_position_line('turret', 10.0, 1))['degrees'] == 10.0
    with pytest.raises(ValueError):
        arm_position_line('turret', 9.0, 1)
    with pytest.raises(ValueError):
        arm_position_line('shoulder', 10.0, 1)


def test_parse_state_keeps_valid_sensor_data():
    state = parse_state(
        '{"type":"state","left_ticks":12,"right_ticks":15,'
        '"front_m":0.4,"left_m":null,"right_m":1.2}'
    )
    assert state['left_ticks'] == 12
    assert state['front_m'] == 0.4
    assert state['left_m'] is None


def test_parse_state_keeps_imu_sample():
    state = parse_state(
        '{"type":"state","imu":{"ax_g":0.0,"ay_g":0.1,"az_g":1.0,'
        '"gx_dps":0.0,"gy_dps":0.0,"gz_dps":2.5}}')
    assert state['imu']['az_g'] == 1.0


def test_parse_state_keeps_servo_target_acknowledgement():
    state = parse_state(
        '{"type":"state","arm":{"turret_deg":90.0,"shoulder_deg":null}}')
    assert state['arm']['turret_deg'] == 90.0


def test_imu_yaw_rate_converts_degrees_per_second_to_radians():
    assert Esp32Bridge.imu_yaw_rate({'imu': {'gz_dps': 180.0}}) == pytest.approx(3.14159265)


def test_parse_state_rejects_invalid_distance():
    with pytest.raises(ValueError):
        parse_state('{"type":"state","front_m":-0.1}')


def test_serial_disconnect_clears_old_command_and_encoder_baseline():
    from types import SimpleNamespace
    from geometry_msgs.msg import Twist
    statuses, warnings = [], []
    serial = SimpleNamespace(close=lambda: None)
    node = SimpleNamespace(serial=serial, serial_buffer=b'partial', last_command=Twist(),
                           last_command_time=12.0, last_encoder_ticks=(10, 20),
                           last_odom_time=object(), publish_status=statuses.append,
                           get_logger=lambda: SimpleNamespace(warning=warnings.append))
    Esp32Bridge.serial_disconnected(node, OSError('serial lost'))
    assert node.serial is None and node.serial_buffer == b''
    assert node.last_command_time is None and node.last_encoder_ticks is None
    assert node.last_odom_time is None and statuses and warnings


def test_reconnection_first_command_is_zero():
    from types import SimpleNamespace
    from geometry_msgs.msg import Twist
    import json
    sent = []
    node = SimpleNamespace(transport_name='serial', serial=None, next_serial_retry=0,
                           last_command=Twist(), last_command_time=100.0, sequence=0,
                           read_serial=lambda: None)
    node.last_command.linear.x = 0.1
    node.open_transport = lambda: setattr(node, 'serial', SimpleNamespace(write=sent.append))
    node.clamp_command = lambda: node.last_command
    Esp32Bridge.exchange(node)
    assert json.loads(sent[0])['linear_mps'] == 0.0
    assert node.last_command_time is None
