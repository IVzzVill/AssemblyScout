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


def test_candidate_requires_two_fresh_frames_and_tolerates_one_gap():
    detector = MarkerConfirmation()
    assert not detector.update(True, 0.0)
    assert not detector.update(False, 0.06)
    assert detector.update(True, 0.12)
    assert not detector.update(False, 0.18)
    assert not detector.update(True, 1.0)
    assert detector.update(True, 1.06)


def test_marker_detected_in_middle_of_roi_but_not_at_top():
    image = frame()
    cv2.rectangle(image, (300, 250), (340, 440), (255, 0, 0), -1)
    cv2.rectangle(image, (240, 330), (400, 343), (0, 0, 255), -1)
    assert detect_marker(image) is not None
    image = frame()
    cv2.rectangle(image, (300, 250), (340, 440), (255, 0, 0), -1)
    cv2.rectangle(image, (240, 245), (400, 258), (0, 0, 255), -1)
    assert detect_marker(image) is None


def test_final_marker_can_be_detected_earlier_but_still_must_cross_blue():
    image = frame()
    cv2.rectangle(image, (300, 250), (340, 440), (255, 0, 0), -1)
    cv2.rectangle(image, (240, 255), (400, 268), (0, 0, 255), -1)
    assert detect_marker(image) is None
    assert detect_marker(image, final=True) is not None
    image = frame()
    cv2.rectangle(image, (300, 250), (340, 440), (255, 0, 0), -1)
    cv2.rectangle(image, (20, 255), (180, 268), (0, 0, 255), -1)
    assert detect_marker(image, final=True) is None


def test_final_marker_handles_wide_blue_strip_near_top_of_roi():
    image = frame()
    cv2.rectangle(image, (285, 250), (355, 440), (255, 0, 0), -1)
    cv2.rectangle(image, (220, 255), (430, 268), (0, 0, 255), -1)
    assert detect_marker(image, final=True) is not None


def test_rejects_red_bar_without_crossing_blue():
    image = frame()
    cv2.rectangle(image, (250, 365), (390, 375), (255, 0, 0), -1)
    cv2.rectangle(image, (245, 395), (395, 408), (0, 0, 255), -1)
    assert detect_marker(image) is None


def test_confirmation_tolerates_slow_frames_but_rejects_old_detection():
    detector = MarkerConfirmation()
    assert not detector.update(True, 0.0)
    assert detector.update(True, .6)
    assert not detector.update(True, 1.5)
