from gestures import COOLDOWN_SECONDS, HOLD_SECONDS, GestureReader

FIST = [0, 0, 0, 0, 0]
PALM = [1, 1, 1, 1, 1]
INDEX = [0, 1, 0, 0, 0]
PEACE = [0, 1, 1, 0, 0]


def test_poses():
    read = GestureReader().update
    assert read(INDEX, 0) == {"pose": "pen", "pen": True, "command": None}
    assert read(PEACE, 0)["pose"] == "lift" and not read(PEACE, 0)["pen"]
    assert read([0, 0, 1, 0, 0], 0)["pose"] == "idle"
    assert read(FIST, 0)["pen"] is False and read(PALM, 0)["pen"] is False
    assert read(None, 0)["pose"] == "none" and read([], 0)["pose"] == "none"


def test_pen_works_with_the_thumb_in_any_position():
    read = GestureReader().update
    assert read([1, 1, 0, 0, 0], 0)["pen"] is True


def test_fist_must_be_held_before_it_undoes():
    reader = GestureReader()
    assert reader.update(FIST, 10.0)["command"] is None
    assert reader.update(FIST, 10.0 + HOLD_SECONDS - 0.05)["command"] is None
    assert reader.update(FIST, 10.0 + HOLD_SECONDS + 0.01)["command"] == "undo"


def test_open_hand_redoes():
    reader = GestureReader()
    reader.update(PALM, 0.0)
    assert reader.update(PALM, HOLD_SECONDS + 0.01)["command"] == "redo"


def test_holding_does_not_repeat_the_command():
    reader = GestureReader()
    reader.update(FIST, 0.0)
    assert reader.update(FIST, 1.0)["command"] == "undo"
    for t in (2.0, 3.0, 10.0):
        assert reader.update(FIST, t)["command"] is None


def test_releasing_and_holding_again_fires_again_after_the_cooldown():
    reader = GestureReader()
    reader.update(FIST, 0.0)
    assert reader.update(FIST, 1.0)["command"] == "undo"
    reader.update(INDEX, 1.1)                               # let go
    reader.update(FIST, 1.2)                                # make a fist again
    assert reader.update(FIST, 1.0 + COOLDOWN_SECONDS - 0.05)["command"] is None   # still cooling down
    assert reader.update(FIST, 1.0 + COOLDOWN_SECONDS + 0.01)["command"] == "undo"


def test_losing_the_hand_restarts_the_hold_timer():
    reader = GestureReader()
    reader.update(FIST, 0.0)
    reader.update(None, 0.5)                                # hand left the picture
    assert reader.update(FIST, 0.9)["command"] is None      # the clock started again at 0.9
    assert reader.update(FIST, 0.9 + HOLD_SECONDS + 0.01)["command"] == "undo"


def test_changing_pose_restarts_the_hold_timer():
    reader = GestureReader()
    reader.update(FIST, 0.0)
    reader.update(PALM, 0.5)
    assert reader.update(PALM, 0.5 + HOLD_SECONDS - 0.05)["command"] is None
