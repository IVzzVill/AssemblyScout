import cv2
import numpy as np
from assemblyscout_physical.physical_markers import MarkerConfirmation, detect_marker


def frame():
    return np.full((480, 640, 3), 100, dtype=np.uint8)


def test_real_bar_crosses_blue_even_when_red_covers_it():
    image = frame()
    cv2.rectangle(image, (300, 250), (340, 440), (255, 0, 0), -1)
    cv2.rectangle(image, (240, 395), (400, 408), (0, 0, 255), -1)
    assert detect_marker(image) is not None


def test_rejects_red_speck_thin_line_and_bar_away_from_blue():
    for rect in [((312, 398), (316, 402)), ((250, 398), (390, 400)),
                 ((20, 395), (180, 408))]:
        image = frame()
        cv2.rectangle(image, (300, 250), (340, 440), (255, 0, 0), -1)
        cv2.rectangle(image, *rect, (0, 0, 255), -1)
        assert detect_marker(image) is None


def test_candidate_requires_three_distinct_frames():
    detector = MarkerConfirmation()
    assert not detector.update(True)
    assert not detector.update(True)
    assert not detector.update(False)
    assert not detector.update(True)
    assert not detector.update(True)
    assert detector.update(True)


def test_rejects_red_bar_without_crossing_blue():
    image = frame()
    cv2.rectangle(image, (250, 365), (390, 375), (255, 0, 0), -1)
    cv2.rectangle(image, (245, 395), (395, 408), (0, 0, 255), -1)
    assert detect_marker(image) is None
