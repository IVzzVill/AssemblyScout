"""Verifica la fusión en el método real sin serial ni movimiento."""
import math
from types import SimpleNamespace as NS
import pytest
from assemblyscout_hardware.esp32_bridge import Esp32Bridge
from rclpy.time import Time


def integrate(gyro, elapsed=0.1):
    params = dict(left_ticks_per_meter=1000., right_ticks_per_meter=1000.,
                  wheel_track_m=.2, left_encoder_sign=1., right_encoder_sign=1.,
                  use_imu_heading=True, imu_yaw_weight=.35,
                  odom_frame_id='odom', base_frame_id='base_link')
    messages = []
    node = NS(last_encoder_ticks=(0, 0), last_odom_time=Time(seconds=1),
              odom_x=0., odom_y=0., odom_heading=0.,
              get_parameter=lambda k: NS(value=params[k]),
              get_clock=lambda: NS(now=lambda: Time(seconds=1+elapsed)),
              imu_yaw_rate=Esp32Bridge.imu_yaw_rate,
              odom_publisher=NS(publish=messages.append))
    state = dict(left_ticks=0, right_ticks=20, imu=gyro)
    Esp32Bridge.publish_odometry(node, state)
    assert len(messages) == 1
    return node.odom_heading


def test_combines_gyro_and_encoders():
    assert integrate({'gz_dps': 90}) == pytest.approx(.65*.1+.35*math.pi/2*.1)


@pytest.mark.parametrize('gyro', [None, {}, {'gz_dps': float('nan')}])
def test_missing_invalid_imu_falls_back_to_encoders(gyro):
    assert integrate(gyro) == pytest.approx(.1)


def test_does_not_integrate_gyro_across_telemetry_gap():
    assert integrate({'gz_dps':90}, elapsed=2.) == pytest.approx(.1)
