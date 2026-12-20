import numpy as np
import pytest

from engine import MODES, Engine

FRAME = np.zeros((360, 640, 3), np.uint8)
PEN, FIST = (0, 1, 0, 0, 0), (0, 0, 0, 0, 0)


class FakeTracker:
    def __init__(self):
        self.hands, self.closed, self.draw_args = [], False, []

    def track(self, frame, draw=False):
        self.draw_args.append(draw)
        return self.hands

    def close(self):
        self.closed = True


class Spy:
    """A control that records how the engine uses it."""

    def __init__(self, log, name, fail=False):
        self.log, self.name, self.fail = log, name, fail

    def activate(self):
        self.log.append((self.name, "activate"))

    def deactivate(self):
        self.log.append((self.name, "deactivate"))

    def update(self, hand, now):
        self.log.append((self.name, "update"))
        if self.fail:
            raise RuntimeError("the mouse broke")
        return {"seen": hand is not None}


@pytest.fixture
def tracker():
    return FakeTracker()


@pytest.fixture
def engine(tracker, system):
    return Engine(640, 360, system=system, tracker=tracker)


def test_starts_in_draw_mode_disarmed_and_reports_no_hand(engine):
    assert engine.mode == "draw" and engine.armed is False
    result = engine.process(FRAME, 0)
    assert result == {"mode": "draw", "armed": False, "hands": [], "fingers": [],
                      "state": {"pose": "none", "pen": False}, "events": []}


def test_a_hand_is_reported_as_shares_of_the_picture(engine, tracker, make_hand):
    tracker.hands = [make_hand(fingers=PEN, tip=(320, 72))]
    result = engine.process(FRAME, 0)
    assert result["hands"][0][8] == [0.5, 0.2]
    assert result["fingers"] == [list(PEN)]
    assert result["state"] == {"pose": "pen", "pen": True}
    assert engine.hand is tracker.hands[0]


def test_commands_come_out_as_events_not_state(engine, tracker, make_hand):
    tracker.hands = [make_hand(fingers=FIST)]
    engine.process(FRAME, 0.0)
    result = engine.process(FRAME, 0.8)
    assert result["events"] == ["undo"]
    assert "events" not in result["state"]
    assert engine.process(FRAME, 0.9)["events"] == []


def test_draw_flag_reaches_the_tracker(engine, tracker):
    engine.process(FRAME, 0)
    engine.process(FRAME, 0, draw=True)
    assert tracker.draw_args == [False, True]


def test_two_hands_are_all_reported_and_the_first_one_is_used(engine, tracker, make_hand):
    tracker.hands = [make_hand(fingers=PEN), make_hand(fingers=FIST)]
    result = engine.process(FRAME, 0)
    assert len(result["hands"]) == 2 and len(result["fingers"]) == 2
    assert result["state"]["pose"] == "pen"


def test_unknown_modes_and_modes_without_system_control_are_refused(engine, tracker):
    with pytest.raises(ValueError, match="unknown mode"):
        engine.set_mode("dance")
    assert engine.mode == "draw"
    no_system = Engine(640, 360, tracker=tracker)
    no_system.set_mode("keyboard")                        # keyboard types inside the app only
    for mode in ("mouse", "volume", "zoom", "media"):
        with pytest.raises(ValueError, match="needs system control"):
            no_system.set_mode(mode)
    assert no_system.mode == "keyboard"


def test_every_mode_can_be_selected(engine):
    for mode in MODES:
        engine.set_mode(mode)
        assert engine.mode == mode


def test_switching_modes_deactivates_the_old_and_activates_the_new(engine):
    log = []
    engine.controls["draw"], engine.controls["keyboard"] = Spy(log, "draw"), Spy(log, "keyboard")
    engine.set_mode("keyboard")
    engine.set_mode("keyboard")                           # same mode again: nothing happens
    assert log == [("draw", "deactivate"), ("keyboard", "activate")]
    assert engine.process(FRAME, 0)["state"] == {"seen": False}


def test_computer_controls_stay_off_until_armed(engine, system):
    log = []
    engine.controls["mouse"] = Spy(log, "mouse")
    engine.set_mode("mouse")
    result = engine.process(FRAME, 0)
    assert log == [] and result["state"] == {} and result["armed"] is False

    engine.set_armed(True)
    assert log == [("mouse", "activate")]
    engine.process(FRAME, 0.1)
    assert log[-1] == ("mouse", "update")

    engine.set_armed(False)
    assert log[-2:] == [("mouse", "update"), ("mouse", "deactivate")]
    engine.process(FRAME, 0.2)
    assert log[-1] == ("mouse", "deactivate")             # no update while disarmed
    assert system.named("reset_zoom")                     # disarming hands the screen back


def test_arming_while_in_draw_mode_does_not_activate_anything_else(engine):
    log = []
    engine.controls["mouse"] = Spy(log, "mouse")
    engine.set_armed(True)
    assert log == []
    engine.set_mode("mouse")
    assert log == [("mouse", "activate")]


def test_a_failing_control_is_reported_and_the_engine_keeps_going(engine, tracker, make_hand):
    log = []
    engine.set_armed(True)
    engine.controls["mouse"] = Spy(log, "mouse", fail=True)
    engine.set_mode("mouse")
    tracker.hands = [make_hand()]
    result = engine.process(FRAME, 0)
    assert result["state"] == {"error": "the mouse broke"}
    assert engine.process(FRAME, 0.1)["hands"]            # still tracking


def test_real_volume_control_reads_the_system_volume_when_it_starts(engine, tracker, system, make_hand):
    engine.set_armed(True)
    engine.set_mode("volume")
    tracker.hands = [make_hand(pinch=1.4)]
    state = engine.process(FRAME, 0)["state"]
    assert abs(state["level"] - 0.65) < 1e-9 and system.named("volume")


def test_close_stops_everything_and_can_be_repeated(engine, tracker, system):
    log = []
    engine.set_armed(True)
    engine.controls["mouse"] = Spy(log, "mouse")
    engine.set_mode("mouse")
    engine.close()
    engine.close()
    assert tracker.closed and ("mouse", "deactivate") in log and engine.armed is False
    assert len(system.named("reset_zoom")) >= 1
    with pytest.raises(RuntimeError, match="closed"):
        engine.process(FRAME, 0)


def test_close_still_closes_the_tracker_if_giving_the_screen_back_fails(tracker, system):
    system.reset_zoom = lambda: (_ for _ in ()).throw(RuntimeError("no display"))
    engine = Engine(640, 360, system=system, tracker=tracker)
    with pytest.raises(RuntimeError):
        engine.close()
    assert tracker.closed


def test_the_default_tracker_is_the_real_one(world):
    engine = Engine(640, 360)
    result = engine.process(FRAME, 0)
    assert result["hands"] and result["state"]["pose"] == "pen"
    engine.close()
    assert world["tracker_closed"]
