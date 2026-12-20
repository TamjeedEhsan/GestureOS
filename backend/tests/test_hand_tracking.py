import numpy as np

FRAME = np.zeros((360, 640, 3), np.uint8)


def landmarks(**moved):
    """21 points: palm 100 px tall (wrist at y=300, middle knuckle at y=200), everything else in a clump."""
    points = {i: (320, 250) for i in range(21)}
    points.update({0: (320, 300), 9: (320, 200)})
    points.update({int(k[1:]): v for k, v in moved.items()})
    return [[i, *points[i]] for i in range(21)]


def test_track_returns_a_hand_in_pixels_and_as_shares_of_the_picture(world):
    from hand_tracking import HandTracker
    hands = HandTracker().track(FRAME)
    assert len(hands) == 1
    hand = hands[0]
    assert len(hand.landmarks) == 21
    assert hand.tip == (320, 72)                         # 0.5 * 640, 0.2 * 360
    assert hand.fingers == [0, 1, 0, 0, 0]
    assert hand.normalized()[8] == [0.5, 0.2]
    assert all(0 <= v <= 1 for point in hand.normalized() for v in point)


def test_no_hand_gives_an_empty_list(world):
    from hand_tracking import HandTracker
    world["hand"] = False
    assert HandTracker().track(FRAME) == []


def test_tracking_state_is_forgotten_after_the_hand_is_gone_for_a_while(world):
    from hand_tracking import HandTracker
    tracker = HandTracker()
    tracker.track(FRAME)
    assert tracker.previous_landmarks is not None
    world["hand"] = False
    for _ in range(5):
        tracker.track(FRAME)
    assert tracker.previous_landmarks is not None        # a short gap is bridged
    tracker.track(FRAME)
    assert tracker.previous_landmarks is None            # six missed frames: start fresh


def test_close_closes_mediapipe(world):
    from hand_tracking import HandTracker
    HandTracker().close()
    assert world["tracker_closed"]


def test_fingers_up_reads_a_raised_index_finger(world):
    from hand_tracking import HandTracker
    lm = landmarks(p8=(320, 150))                        # index tip far above its middle joint
    assert HandTracker().fingers_up(lm) == [0, 1, 0, 0, 0]


def test_fingers_up_does_not_flicker_when_a_fingertip_hovers_near_its_joint(world):
    from hand_tracking import HandTracker
    tracker = HandTracker()
    assert tracker.fingers_up(landmarks(p12=(320, 150)))[2] == 1       # middle finger clearly up
    assert tracker.fingers_up(landmarks(p12=(320, 245)))[2] == 1       # barely moved: keeps its state
    assert tracker.fingers_up(landmarks(p12=(320, 320)))[2] == 0       # clearly down


def test_hand_pinch_and_size(make_hand):
    assert make_hand(pinch=0.2).pinching is True
    assert make_hand(pinch=0.8).pinching is False
    hand = make_hand(pinch=0.5)
    assert hand.palm == 100 and abs(hand.pinch_ratio - 0.5) < 1e-9
    assert hand.tip == (320, 180)


def test_smoothing_keeps_a_still_hand_still(world):
    from hand_tracking import HandTracker
    tracker = HandTracker()
    first = tracker.track(FRAME)[0].landmarks
    second = tracker.track(FRAME)[0].landmarks
    assert first == second
