import json

import pytest

from assemblyscout_physical.pose_store import DEFAULTS, load_poses, save_pose
from assemblyscout_physical.station_arm import HomeSequence, cell_offsets, inspection_wait


def test_save_keeps_other_station_and_offsets(tmp_path):
    path = tmp_path / 'poses.json'
    pose = {'turret': 35, 'shoulder': 110, 'elbow': 150}
    save_pose(1, pose, path)
    stored = load_poses(path)
    assert stored['1'] == pose
    assert stored['2'] == DEFAULTS['2']
    assert cell_offsets(1, stored)['turret'] == pytest.approx(-0.9599310886)
    save_pose(2, {'turret': 15, 'shoulder': 100, 'elbow': 140}, path)
    assert load_poses(path)['1'] == pose


def test_invalid_data_does_not_replace_saved_pose(tmp_path):
    path = tmp_path / 'poses.json'
    save_pose(1, DEFAULTS['1'], path)
    before = path.read_text()
    with pytest.raises(ValueError):
        save_pose(2, {'turret': 0, 'shoulder': 90, 'elbow': 160}, path)
    assert path.read_text() == before
    path.write_text(json.dumps({'1': DEFAULTS['1']}))
    with pytest.raises(ValueError):
        load_poses(path)


def test_long_servo_travel_gets_extra_time():
    pose = {'turret': 10, 'shoulder': 20, 'elbow': 20}
    assert inspection_wait(pose) > 11
    sequence = HomeSequence(pose)
    assert dict(sequence.steps)['elbow'] > 11
