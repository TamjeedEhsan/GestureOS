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
    assert engine.process(FRAME, 0)["state"] == {"seen": False, "exit_progress": 0.0}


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
    assert result["state"]["error"] == "the mouse broke"
    assert engine.process(FRAME, 0.1)["hands"]            # still tracking


def test_a_repeating_failure_is_logged_once_not_every_frame(engine, tracker, make_hand, caplog):
    engine.set_armed(True)
    engine.controls["mouse"] = Spy([], "mouse", fail=True)
    engine.set_mode("mouse")
    tracker.hands = [make_hand()]
    for i in range(50):
        assert engine.process(FRAME, i * 0.03)["state"]["error"] == "the mouse broke"
    assert len([r for r in caplog.records if "failed" in r.getMessage()]) == 1


def test_a_failure_that_went_away_is_logged_again_if_it_comes_back(engine, tracker, make_hand, caplog):
    engine.set_armed(True)
    spy = Spy([], "mouse", fail=True)
    engine.controls["mouse"] = spy
    engine.set_mode("mouse")
    tracker.hands = [make_hand()]
    engine.process(FRAME, 0)
    spy.fail = False
    assert "error" not in engine.process(FRAME, 0.1)["state"]
    spy.fail = True
    engine.process(FRAME, 0.2)
    assert len([r for r in caplog.records if "failed" in r.getMessage()]) == 2


def test_real_volume_control_reads_the_system_volume_when_it_starts(engine, tracker, system, make_hand):
    engine.set_armed(True)
    engine.set_mode("volume")
    tracker.hands = [make_hand(pinch=0.83)]               # the hand sits at about 50%
    state = engine.process(FRAME, 0)["state"]
    assert state["level"] == 0.5 and not system.named("volume")        # nothing changes while it settles
    state = engine.process(FRAME, SETTLE + 0.1)["state"]
    assert state["engaged"] is True and abs(state["level"] - 0.5) < 0.01


# --- safety in the modes that act on the computer ------------------------------------------------------
SETTLE, EMERGENCY = 1.5, 2.0


def system_mode(engine, mode="mouse", spy=True):
    log = []
    if spy:
        engine.controls[mode] = Spy(log, mode)
    engine.set_armed(True)
    engine.set_mode(mode)
    return log


def test_hands_are_ignored_for_1_5_seconds_after_a_system_mode_starts(engine, tracker, make_hand):
    system_mode(engine)
    tracker.hands = [make_hand(fingers=PEN)]
    for t in (0.0, 0.5, 1.0, 1.49):
        result = engine.process(FRAME, t)
        assert result["state"]["seen"] is False                      # the control got no hand
        assert result["state"]["settling"] == pytest.approx(SETTLE - t, abs=1e-3)
        assert result["hands"]                                       # but the page still sees the hand
    result = engine.process(FRAME, 1.5)
    assert result["state"]["seen"] is True and result["state"]["settling"] == 0


def test_the_settle_time_starts_with_the_first_picture_after_the_mode_starts(engine, tracker, make_hand):
    system_mode(engine)
    tracker.hands = [make_hand(fingers=PEN)]
    assert engine.process(FRAME, 100.0)["state"]["seen"] is False     # a late first picture is fine
    assert engine.process(FRAME, 101.4)["state"]["seen"] is False
    assert engine.process(FRAME, 101.5)["state"]["seen"] is True


def test_the_settle_time_starts_again_for_every_system_mode_and_every_arming(engine, tracker, make_hand):
    log = system_mode(engine)
    engine.controls["volume"] = Spy(log, "volume")
    tracker.hands = [make_hand(fingers=PEN)]
    engine.process(FRAME, 0.0)
    assert engine.process(FRAME, 2.0)["state"]["seen"] is True
    engine.set_mode("volume")
    engine.process(FRAME, 2.1)
    assert engine.process(FRAME, 3.0)["state"]["seen"] is False       # settling again
    assert engine.process(FRAME, 3.7)["state"]["seen"] is True
    engine.set_armed(False)
    engine.set_armed(True)
    engine.process(FRAME, 4.0)
    assert engine.process(FRAME, 4.5)["state"]["seen"] is False


def test_keyboard_mode_has_no_settle_time_and_no_emergency_stop_but_an_exit_fist(engine, tracker, make_hand):
    engine.set_mode("keyboard")
    tracker.hands = [make_hand(fingers=PEN)]
    result = engine.process(FRAME, 0.0)
    assert "settling" not in result["state"] and "emergency_progress" not in result["state"]
    assert result["state"]["exit_progress"] == 0.0


def test_a_real_mouse_does_not_click_a_pinch_that_is_already_closed_after_the_delay(engine, tracker, system, make_hand):
    system_mode(engine, "mouse", spy=False)
    tracker.hands = [make_hand(pinch=0.2)]
    for t in (0.0, 1.0, 1.6, 2.0, 3.0):
        engine.process(FRAME, t)
    assert not system.named("click") and not system.named("mouse_down")
    tracker.hands = [make_hand(pinch=0.8)]
    engine.process(FRAME, 3.1)
    tracker.hands = [make_hand(pinch=0.2)]
    engine.process(FRAME, 3.2)
    tracker.hands = [make_hand(pinch=0.8)]
    engine.process(FRAME, 3.3)                                       # the pinch opens: that is the click
    assert len(system.named("click")) == 1


def test_real_media_does_nothing_for_a_shape_held_through_the_delay(engine, tracker, system, make_hand):
    system_mode(engine, "media", spy=False)
    palm = (0, 1, 1, 1, 1)
    tracker.hands = [make_hand(fingers=palm)]
    for t in (0.0, 0.5, 1.0, 1.6, 2.5, 4.0):
        engine.process(FRAME, t)
    assert not system.named("key")
    tracker.hands = [make_hand(fingers=(0, 0, 1, 0, 0))]
    engine.process(FRAME, 4.1)
    tracker.hands = [make_hand(fingers=palm)]
    for t in (4.2, 4.5, 5.0):
        engine.process(FRAME, t)
    assert system.named("key") == [("key", "playpause")]


# --- emergency stop ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["mouse", "volume", "zoom", "media"])
def test_a_fist_held_for_2_seconds_switches_everything_off_and_returns_to_draw(engine, tracker, system, make_hand, mode):
    system_mode(engine, mode, spy=False)
    tracker.hands = [make_hand(fingers=FIST)]
    for i in range(0, 60):                                           # 30 pictures a second, almost 2 seconds
        result = engine.process(FRAME, i / 30)
        assert result["mode"] == mode and result["events"] == []
    assert 0.9 < result["state"]["emergency_progress"] < 1.0
    result = engine.process(FRAME, EMERGENCY)
    assert result["events"] == ["emergency_stop"]
    assert result["mode"] == "draw" and result["armed"] is False and result["state"] == {}
    assert engine.mode == "draw" and engine.armed is False
    assert system.named("reset_zoom")                                # the screen is given back at normal size
    assert not system.named("click") and not system.named("volume") and not system.named("key")


def test_the_emergency_stop_works_during_the_settle_delay_and_deactivates_the_control(engine, tracker, make_hand):
    log = system_mode(engine)
    tracker.hands = [make_hand(fingers=FIST)]
    engine.process(FRAME, 0.0)
    result = engine.process(FRAME, EMERGENCY)                        # settle is over at 1.5, but it did not matter
    assert result["events"] == ["emergency_stop"] and ("mouse", "deactivate") in log


def test_progress_shows_how_long_the_fist_has_been_held(engine, tracker, make_hand):
    system_mode(engine)
    tracker.hands = [make_hand(fingers=FIST)]
    progress = [engine.process(FRAME, t)["state"]["emergency_progress"] for t in (0.0, 0.5, 1.0, 1.5)]
    assert progress == [0.0, 0.25, 0.5, 0.75]
    tracker.hands = [make_hand(fingers=PEN)]
    assert engine.process(FRAME, 1.6)["state"]["emergency_progress"] == pytest.approx(0.8, abs=1e-3)   # grace
    assert engine.process(FRAME, 2.0 - 0.01 + 0.0)["state"]["emergency_progress"] == 0.0               # 0.4 s open


def test_a_fist_that_flickers_open_for_a_moment_keeps_counting(engine, tracker, make_hand):
    system_mode(engine)
    fist, open_hand = make_hand(fingers=FIST), make_hand(fingers=PEN)
    tracker.hands = [fist]
    engine.process(FRAME, 0.0)
    engine.process(FRAME, 1.0)
    tracker.hands = [open_hand]
    engine.process(FRAME, 1.1)                                       # 0.1 s open
    tracker.hands = [fist]
    engine.process(FRAME, 1.2)
    result = engine.process(FRAME, 2.0)
    assert result["events"] == ["emergency_stop"]


def test_a_fist_that_opens_for_longer_starts_over(engine, tracker, make_hand):
    system_mode(engine)
    fist, open_hand = make_hand(fingers=FIST), make_hand(fingers=PEN)
    tracker.hands = [fist]
    engine.process(FRAME, 0.0)
    engine.process(FRAME, 1.0)
    tracker.hands = [open_hand]
    engine.process(FRAME, 1.1)
    engine.process(FRAME, 1.6)                                       # open for more than 0.3 s
    tracker.hands = [fist]
    engine.process(FRAME, 1.7)
    result = engine.process(FRAME, 3.0)                              # only 1.3 s of the new fist
    assert result["events"] == [] and result["mode"] == "mouse"
    assert engine.process(FRAME, 3.7)["events"] == ["emergency_stop"]


def test_losing_the_hand_for_longer_than_the_grace_starts_over(engine, tracker, make_hand):
    system_mode(engine)
    tracker.hands = [make_hand(fingers=FIST)]
    engine.process(FRAME, 0.0)
    engine.process(FRAME, 1.9)
    tracker.hands = []
    engine.process(FRAME, 2.5)
    tracker.hands = [make_hand(fingers=FIST)]
    result = engine.process(FRAME, 2.6)
    assert result["state"]["emergency_progress"] == 0.0 and result["mode"] == "mouse"


def test_a_closed_fist_never_clicks_or_moves_the_volume_while_it_is_counting(engine, tracker, system, make_hand):
    system_mode(engine)
    tracker.hands = [make_hand(fingers=FIST, pinch=0.1)]             # a fist has thumb and index close together
    for t in (2.0, 2.5, 3.0):                                        # settle is over
        assert engine.process(FRAME, t)["state"]["seen"] is False    # the control sees no hand
    assert not system.named("click")


def test_a_fist_does_not_stop_anything_in_draw_mode_where_it_is_the_undo_gesture(engine, tracker, make_hand):
    tracker.hands = [make_hand(fingers=FIST)]
    events = []
    for i in range(0, 300):                                          # ten seconds
        result = engine.process(FRAME, i / 30)
        events += result["events"]
        assert result["mode"] == "draw" and "emergency_progress" not in result["state"]
    assert events and set(events) == {"undo"} and "emergency_stop" not in events


def test_other_hand_shapes_never_trigger_the_emergency_stop(engine, tracker, make_hand):
    system_mode(engine)
    for fingers in ((0, 1, 0, 0, 0), (0, 1, 1, 1, 1), (1, 1, 1, 1, 1), (1, 0, 0, 0, 0), (0, 0, 0, 0, 1)):
        tracker.hands = [make_hand(fingers=fingers)]
        for t in range(0, 100):
            result = engine.process(FRAME, 10 * sum(fingers) + t / 10)
            assert result["events"] == [] and result["mode"] == "mouse"


def test_after_an_emergency_stop_a_system_mode_can_be_used_again_with_a_fresh_delay(engine, tracker, make_hand):
    log = system_mode(engine)
    tracker.hands = [make_hand(fingers=FIST)]
    engine.process(FRAME, 0.0)
    assert engine.process(FRAME, 2.0)["events"] == ["emergency_stop"]
    engine.controls["mouse"] = Spy(log, "mouse")
    engine.set_armed(True)
    engine.set_mode("mouse")
    tracker.hands = [make_hand(fingers=PEN)]
    assert engine.process(FRAME, 3.0)["state"]["seen"] is False
    assert engine.process(FRAME, 4.5)["state"]["seen"] is True
    assert engine.process(FRAME, 4.6)["state"]["emergency_progress"] == 0.0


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


# --- keyboard: the exit fist --------------------------------------------------------------------------
def test_a_fist_held_for_1_5_seconds_leaves_keyboard_mode_and_types_nothing(engine, tracker, make_hand):
    engine.set_mode("keyboard")
    tracker.hands = [make_hand(fingers=FIST, pinch=0.1)]            # fist: thumb and index close together
    for i in range(0, 44):
        result = engine.process(FRAME, i / 30)
        assert result["mode"] == "keyboard" and result["events"] == [] and result["state"]["pressed"] is None
    assert 0.9 < result["state"]["exit_progress"] < 1.0
    result = engine.process(FRAME, 1.5)
    assert result["events"] == ["exit_mode"] and result["mode"] == "draw" and engine.mode == "draw"
    assert engine.controls["keyboard"].text == ""                   # the closing hand typed nothing


def test_keyboard_exit_needs_a_fist_and_a_flickering_fist_keeps_counting(engine, tracker, make_hand):
    engine.set_mode("keyboard")
    for fingers in ((0, 1, 0, 0, 0), (0, 1, 1, 1, 1), (1, 1, 1, 1, 1)):
        tracker.hands = [make_hand(fingers=fingers)]
        for i in range(0, 120):
            assert engine.process(FRAME, i / 30)["mode"] == "keyboard"
    fist, flat = make_hand(fingers=FIST), make_hand(fingers=PEN)
    tracker.hands = [fist]
    engine.process(FRAME, 10.0)
    tracker.hands = [flat]
    engine.process(FRAME, 10.2)
    tracker.hands = [fist]
    engine.process(FRAME, 10.3)
    assert engine.process(FRAME, 11.5)["events"] == ["exit_mode"]


def test_a_keyboard_press_still_works_and_a_new_keyboard_session_starts_fresh(engine, tracker, make_hand):
    engine.set_mode("keyboard")
    key = engine.controls["keyboard"].keys[0]
    x, y = (key[1] + key[3]) // 2, (key[2] + key[4]) // 2
    tracker.hands = [make_hand(tip=(x, y), pinch=0.8)]
    engine.process(FRAME, 0.0)
    tracker.hands = [make_hand(tip=(x, y), pinch=0.1)]
    assert engine.process(FRAME, 0.1)["state"]["pressed"] == key[0]
    engine.set_mode("draw")
    engine.set_mode("keyboard")
    assert engine.process(FRAME, 5.0)["state"]["exit_progress"] == 0.0


# --- settings -----------------------------------------------------------------------------------------
def test_configure_changes_a_mode_and_remembers_it(engine):
    engine.configure("mouse", {"sensitivity": 1.5, "smoothing": 8})
    assert engine.controls["mouse"].sensitivity == 1.5 and engine.controls["mouse"].smoothing == 8
    assert engine.settings["mouse"]["sensitivity"] == 1.5
    assert engine.settings["media"] == {"hold_seconds": 0.7}          # the others are untouched


@pytest.mark.parametrize("mode,values", [("dance", {}), ("mouse", {"sensitivity": 9}), ("mouse", {"x": 1}),
                                         ("draw", {"y": 1})])
def test_configure_refuses_bad_input_and_changes_nothing(engine, mode, values):
    before = {m: dict(v) for m, v in engine.settings.items()}
    with pytest.raises(ValueError):
        engine.configure(mode, values)
    assert engine.settings == before


def test_apply_settings_gives_every_mode_its_settings(engine):
    engine.apply_settings({"mouse": {"scroll_speed": 9}, "volume": {"speed": 60}, "draw": {}})
    assert engine.controls["mouse"].scroll_speed == 9 and engine.controls["volume"].max_rate == 0.6


# --- only one mode runs, and every mode lets go of what it holds --------------------------------------
def test_switching_modes_never_leaves_two_system_modes_live(engine, tracker, system, make_hand):
    log = []
    for name in ("mouse", "volume", "zoom", "media"):
        engine.controls[name] = Spy(log, name)
    engine.set_armed(True)
    live = []
    for name in ("mouse", "volume", "zoom", "media", "mouse"):
        engine.set_mode(name)
        tracker.hands = [make_hand(fingers=PEN)]
        engine.process(FRAME, 100.0 + len(live))
        live.append(name)
    updates = [entry for entry in log if entry[1] == "update"]
    assert len(updates) == 5 and [u[0] for u in updates] == live          # exactly one control per picture
    activations = [e for e in log if e[1] in ("activate", "deactivate")]
    state = {}
    for name, what in activations:                                         # never two active at once
        state[name] = what == "activate"
        assert sum(state.values()) <= 1


def test_a_drag_is_released_when_the_mode_changes_the_emergency_fires_or_the_engine_closes(engine, tracker, system, make_hand):
    def start_drag():
        engine.set_armed(True)
        engine.set_mode("mouse")
        tracker.hands = [make_hand(pinch=0.8)]
        engine.process(FRAME, 10.0)
        engine.process(FRAME, 12.0)
        tracker.hands = [make_hand(pinch=0.1)]
        engine.process(FRAME, 12.1)
        engine.process(FRAME, 12.8)
        assert system.named("mouse_down") and not system.named("mouse_up")

    start_drag()
    engine.set_mode("volume")
    assert len(system.named("mouse_up")) == 1
    system.calls.clear()
    engine.set_mode("draw")
    engine.set_armed(False)
    start_drag()
    engine.set_armed(False)
    assert len(system.named("mouse_up")) == 1
    system.calls.clear()
    engine.set_mode("draw")
    start_drag()
    engine.close()
    assert len(system.named("mouse_up")) == 1


def test_a_fist_during_a_drag_lets_go_at_once(engine, tracker, system, make_hand):
    engine.set_armed(True)
    engine.set_mode("mouse")
    tracker.hands = [make_hand(pinch=0.8)]
    engine.process(FRAME, 10.0)
    engine.process(FRAME, 12.0)
    tracker.hands = [make_hand(pinch=0.1)]
    engine.process(FRAME, 12.1)
    engine.process(FRAME, 12.8)
    assert system.named("mouse_down")
    tracker.hands = [make_hand(fingers=FIST, pinch=0.1)]
    engine.process(FRAME, 12.9)                                       # the control sees no hand: it lets go
    assert len(system.named("mouse_up")) == 1
