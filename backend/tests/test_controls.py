import pytest

from gestures import DrawMode
from media_control import MediaController
from mouse_control import MouseController
from virtual_keyboard import VirtualKeyboard
from volume_control import VolumeController
from zoom_control import ZoomController

W, H = 640, 360


# --- mouse ----------------------------------------------------------------------------
def test_mouse_moves_towards_the_fingertip_and_smooths(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    state = mouse.update(make_hand(tip=(320, 180)), 0)
    (_, x, y), = system.named("move")
    assert (round(x), round(y)) == (272, 188)           # a fifth of the way from (100,100) to (960,540)
    assert state["pinching"] is False
    assert state["box"] == [100 / W, 100 / H, 540 / W, 260 / H]


def opened(mouse, make_hand, now=-1.0):
    """The hand has been seen with the pinch open, so a click is allowed."""
    mouse.update(make_hand(pinch=0.8), now)
    system = mouse.system
    system.calls.clear()


PINCH, OPEN = 0.2, 0.8
PEACE = (0, 1, 1, 0, 0)


def test_a_quick_pinch_is_a_click_when_it_opens_and_the_cursor_stays_still(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    opened(mouse, make_hand)
    mouse.update(make_hand(pinch=PINCH), 0.0)
    mouse.update(make_hand(pinch=PINCH), 0.2)
    assert not system.named("click") and not system.named("move")      # nothing yet, and no drift
    state = mouse.update(make_hand(pinch=OPEN), 0.3)
    assert len(system.named("click")) == 1 and state["action"] == "click"
    mouse.update(make_hand(pinch=OPEN), 0.4)
    assert len(system.named("click")) == 1                              # one pinch, one click


def test_two_quick_pinches_closer_than_the_cooldown_are_one_click(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    opened(mouse, make_hand)
    for start in (0.0, 0.2):                                            # 0.2 s apart, cooldown is 0.4 s
        mouse.update(make_hand(pinch=PINCH), start)
        mouse.update(make_hand(pinch=OPEN), start + 0.05)
    assert len(system.named("click")) == 1
    mouse.update(make_hand(pinch=PINCH), 0.6)
    mouse.update(make_hand(pinch=OPEN), 0.65)
    assert len(system.named("click")) == 2                              # far enough apart: a second click


def test_a_pinch_held_for_the_drag_time_presses_the_button_follows_the_finger_and_releases(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    opened(mouse, make_hand)
    mouse.update(make_hand(pinch=PINCH, tip=(200, 100)), 0.0)
    assert not system.named("mouse_down")
    state = mouse.update(make_hand(pinch=PINCH, tip=(200, 100)), 0.5)
    assert system.named("mouse_down") and state["dragging"] is True
    system.calls.clear()
    mouse.update(make_hand(pinch=PINCH, tip=(400, 200)), 0.6)
    assert system.named("move")                                         # the cursor follows while dragging
    state = mouse.update(make_hand(pinch=OPEN, tip=(400, 200)), 0.7)
    assert system.named("mouse_up") and state["dragging"] is False
    assert not system.named("click")                                    # a drag is not also a click


def test_losing_the_hand_or_leaving_the_mode_while_dragging_lets_go_of_the_button(system, make_hand):
    for how in ("hand lost", "deactivate"):
        system.calls.clear()
        mouse = MouseController(W, H, system)
        mouse.activate()
        opened(mouse, make_hand)
        mouse.update(make_hand(pinch=PINCH), 0.0)
        mouse.update(make_hand(pinch=PINCH), 0.6)
        assert system.named("mouse_down")
        if how == "hand lost":
            assert mouse.update(None, 0.7)["dragging"] is False
        else:
            mouse.deactivate()
        assert len(system.named("mouse_up")) == 1, how
        mouse.deactivate()
        assert len(system.named("mouse_up")) == 1, "released only once"


def test_a_pinch_that_is_already_closed_when_the_mode_starts_is_neither_click_nor_drag(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    for t in (0.0, 0.3, 0.6, 1.0):
        mouse.update(make_hand(pinch=PINCH), t)
    mouse.update(make_hand(pinch=OPEN), 1.1)
    assert not system.named("click") and not system.named("mouse_down")
    mouse.update(make_hand(pinch=PINCH), 1.5)
    mouse.update(make_hand(pinch=OPEN), 1.6)
    assert len(system.named("click")) == 1                              # a new pinch is a click


def test_index_and_middle_finger_scroll_with_the_hand_and_leave_the_cursor_alone(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    opened(mouse, make_hand)
    mouse.update(make_hand(fingers=PEACE, tip=(320, 200)), 0.0)         # the start: nothing yet
    assert not system.named("scroll")
    state = mouse.update(make_hand(fingers=PEACE, tip=(320, 160)), 0.1)  # hand moved up by 40 of 360 px
    scrolled_up = system.named("scroll")
    assert scrolled_up and scrolled_up[0][1] > 0 and state["scrolling"] is True
    mouse.update(make_hand(fingers=PEACE, tip=(320, 260)), 0.2)         # hand moved down
    assert system.named("scroll")[-1][1] < 0
    assert not system.named("move") and not system.named("click")


def test_scroll_speed_setting_changes_how_far_the_page_moves(system, make_hand):
    totals = {}
    for speed in (2, 8):
        system.calls.clear()
        mouse = MouseController(W, H, system)
        mouse.activate()
        mouse.configure(scroll_speed=speed)
        opened(mouse, make_hand)
        mouse.update(make_hand(fingers=PEACE, tip=(320, 200)), 0.0)
        mouse.update(make_hand(fingers=PEACE, tip=(320, 120)), 0.1)
        totals[speed] = sum(c[1] for c in system.named("scroll"))
    assert totals[8] > totals[2] * 3 > 0


def test_a_small_hand_movement_adds_up_to_whole_lines_and_nothing_is_lost(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    opened(mouse, make_hand)
    y = 200
    mouse.update(make_hand(fingers=PEACE, tip=(320, y)), 0.0)
    for i in range(1, 40):
        mouse.update(make_hand(fingers=PEACE, tip=(320, y - i)), i / 30)   # one pixel up per picture
    total = sum(c[1] for c in system.named("scroll"))
    expected = 39 / H * 5 * 30                                          # speed 5, 30 lines per picture height
    assert abs(total - expected) <= 1


def test_the_peace_sign_never_scrolls_while_pinching_or_dragging(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    opened(mouse, make_hand)
    mouse.update(make_hand(fingers=PEACE, pinch=PINCH, tip=(320, 200)), 0.0)
    mouse.update(make_hand(fingers=PEACE, pinch=PINCH, tip=(320, 100)), 0.1)
    assert not system.named("scroll")


def test_sensitivity_changes_how_much_of_the_picture_reaches_the_screen(system, make_hand):
    results = {}
    for sensitivity in (0.5, 1.0, 2.0):
        system.calls.clear()
        system.mouse = (100, 100)
        mouse = MouseController(W, H, system, smoothing=2)
        mouse.activate()
        mouse.configure(sensitivity=sensitivity)
        mouse.update(make_hand(tip=(400, 180)), 0)                       # right of the middle
        _, x, _ = system.named("move")[0]
        results[sensitivity] = x
        assert mouse.update(make_hand(tip=(400, 180)), 0.1)["box"][0] == pytest.approx(mouse.margin / W)
    assert results[0.5] < results[1.0] < results[2.0]


def test_smoothing_setting_makes_the_cursor_slower_or_steadier(system, make_hand):
    steps = {}
    for smoothing in (2, 12):
        system.calls.clear()
        system.mouse = (100, 100)
        mouse = MouseController(W, H, system)
        mouse.activate()
        mouse.configure(smoothing=smoothing)
        mouse.update(make_hand(tip=(500, 180)), 0)
        steps[smoothing] = system.named("move")[0][1] - 100
    assert steps[2] > steps[12] * 4


def test_mouse_settings_are_checked(system):
    mouse = MouseController(W, H, system)
    for bad in ({"sensitivity": 5}, {"smoothing": 0}, {"nope": 1}, {"scroll_speed": "fast"}, {"click_cooldown": float("nan")}):
        with pytest.raises(ValueError):
            mouse.configure(**bad)
    assert mouse.sensitivity == 1.0 and mouse.smoothing == 5


def test_mouse_does_nothing_without_a_hand(system):
    mouse = MouseController(W, H, system)
    mouse.activate()
    assert mouse.update(None, 0)["pinching"] is False
    assert system.calls == []


# --- volume ---------------------------------------------------------------------------
def run_volume(volume, make_hand, pinch, seconds, start=0.0, fps=30, **hand):
    """Holds the hand at one pinch distance for some seconds; returns the volume after each picture."""
    levels = []
    for i in range(int(seconds * fps) + 1):
        levels.append(volume.update(make_hand(pinch=pinch, **hand), start + i / fps)["level"])
    return levels


def pinch_for(level):
    """The pinch distance (share of the palm) that asks for this volume (0 to 1)."""
    return 0.25 + level * (1.4 - 0.25)


def test_entering_volume_mode_does_not_change_the_volume_to_where_the_hand_is(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    assert volume.level == 0.5                           # starts from the real volume
    levels = run_volume(volume, make_hand, 1.4, 2.0)     # the hand is far from 50%: wide open = 100%
    assert set(levels) == {0.5} and not system.named("volume")
    assert volume.update(make_hand(pinch=1.4), 2.1)["engaged"] is False


def test_volume_takes_hold_when_the_hand_reaches_the_current_volume_then_follows(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    state = volume.update(make_hand(pinch=pinch_for(0.52)), 0.0)    # within 5 points of 50%
    assert state["engaged"] is True
    run_volume(volume, make_hand, pinch_for(0.9), 3.0, start=0.1)
    assert abs(volume.level - 0.9) < 0.02 and system.named("volume")


def test_volume_takes_hold_when_the_hand_sweeps_across_the_volume_between_two_pictures(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    volume.update(make_hand(pinch=pinch_for(0.2)), 0.0)             # below 50%, far away
    assert volume.update(make_hand(pinch=pinch_for(0.2)), 0.03)["engaged"] is False
    assert volume.update(make_hand(pinch=pinch_for(0.8)), 0.06)["engaged"] is True     # jumped past it


def test_volume_changes_about_35_points_a_second_up_and_down(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    volume.update(make_hand(pinch=pinch_for(0.5)), 0.0)
    levels = run_volume(volume, make_hand, 1.4, 1.0, start=0.03)    # wide open = 100%
    assert 0.5 + 0.30 <= levels[-1] <= 0.5 + 0.35 * 1.03 + 1e-9                    # about a third in one second
    assert max(b - a for a, b in zip(levels, levels[1:])) <= 0.35 / 30 + 1e-9
    top = run_volume(volume, make_hand, 1.4, 3.0, start=1.1)
    assert top[-1] == 1.0                                           # it can reach 100%, there is no cap
    before = top[-1]
    down = run_volume(volume, make_hand, 0.25, 1.0, start=4.13)     # closed pinch = 0%
    assert before - 0.35 * 1.03 - 1e-9 <= down[-1] <= before - 0.30
    assert min(b - a for a, b in zip(down, down[1:])) >= -0.35 / 30 - 1e-9


def test_volume_reaches_zero_and_100_percent_but_never_goes_outside(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    volume.update(make_hand(pinch=pinch_for(0.5)), 0.0)
    run_volume(volume, make_hand, 3.0, 4.0, start=0.03)             # far wider than the range
    assert volume.level == 1.0
    run_volume(volume, make_hand, 0.0, 4.0, start=4.1)
    assert volume.level == 0.0
    assert all(0.0 <= c[1] <= 1.0 for c in system.named("volume"))


def test_a_stalled_camera_cannot_make_the_volume_jump(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    volume.update(make_hand(pinch=pinch_for(0.5)), 0.0)
    state = volume.update(make_hand(pinch=1.4), 5.0)                # five seconds without a picture
    assert state["level"] - 0.5 <= 0.35 * 0.1 + 1e-9


def test_volume_is_locked_by_the_pinky(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    state = volume.update(make_hand(fingers=(0, 1, 0, 0, 1), pinch=pinch_for(0.5)), 0)
    assert state["locked"] is True and not system.named("volume") and state["engaged"] is False


def test_volume_needs_a_new_pickup_after_the_pinky_unlocks_or_the_hand_returns(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    volume.update(make_hand(pinch=pinch_for(0.5)), 0.0)
    assert volume.update(make_hand(pinch=pinch_for(0.5)), 0.03)["engaged"] is True
    volume.update(make_hand(fingers=(0, 1, 0, 0, 1), pinch=1.4), 0.06)       # locked, hand moved far away
    state = volume.update(make_hand(pinch=1.4), 0.09)                        # unlocked far from the volume
    assert state["engaged"] is False and state["level"] == volume.level
    volume.update(make_hand(pinch=pinch_for(0.5)), 0.12)
    volume.update(None, 0.15)                                                # hand lost...
    assert volume.update(make_hand(pinch=1.4), 0.18)["engaged"] is False     # ...and back somewhere else
    assert abs(volume.level - 0.5) < 0.01                                  # it did not follow the hand


def test_volume_without_a_hand_changes_nothing(system):
    volume = VolumeController(system)
    volume.activate()
    state = volume.update(None, 0)
    assert state["ratio"] is None and not system.named("volume")


def test_volume_entering_again_does_not_follow_the_hand(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    volume.update(make_hand(pinch=pinch_for(0.5)), 0.0)
    volume.update(make_hand(pinch=pinch_for(0.5)), 0.03)
    system.volume = 0.2                                  # the user changed it elsewhere
    volume.activate()
    state = volume.update(make_hand(pinch=1.4), 1.0)
    assert state["engaged"] is False and state["level"] == 0.2


THREE = (0, 1, 1, 1, 0)       # index, middle and ring finger up


def mute_ready(volume, make_hand, system):
    volume.activate()
    volume.update(make_hand(fingers=(0, 1, 0, 0, 0), pinch=pinch_for(0.5)), -1.0)     # another shape seen first
    system.calls.clear()


def test_three_fingers_held_toggle_the_mute_and_never_move_the_volume(system, make_hand):
    volume = VolumeController(system)
    mute_ready(volume, make_hand, system)
    state = volume.update(make_hand(fingers=THREE, pinch=1.4), 0.0)
    assert state["muted"] is False and state["mute_progress"] == 0.0
    state = volume.update(make_hand(fingers=THREE, pinch=1.4), 0.4)
    assert 0.4 < state["mute_progress"] < 0.6 and not system.named("mute")
    state = volume.update(make_hand(fingers=THREE, pinch=1.4), 0.8)
    assert system.named("mute") == [("mute", True)] and state["muted"] is True
    assert not system.named("volume") and volume.level == 0.5
    assert volume.update(make_hand(fingers=THREE, pinch=1.4), 1.2)["mute_progress"] == 0.0   # cooldown


def test_the_mute_toggles_back_and_cannot_repeat_within_the_cooldown(system, make_hand):
    volume = VolumeController(system)
    mute_ready(volume, make_hand, system)
    for t in (0.0, 0.8):
        volume.update(make_hand(fingers=THREE), t)
    volume.update(make_hand(fingers=(0, 1, 0, 0, 0)), 0.9)
    for t in (1.0, 1.8):
        volume.update(make_hand(fingers=THREE), t)           # 1.0 s after the first: still cooling down
    assert system.named("mute") == [("mute", True)]
    volume.update(make_hand(fingers=(0, 1, 0, 0, 0)), 2.0)
    for t in (2.4, 3.2):
        volume.update(make_hand(fingers=THREE), t)
    assert system.named("mute") == [("mute", True), ("mute", False)]


def test_the_mute_shape_held_when_the_mode_starts_does_nothing_until_another_shape_is_seen(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    for t in (0.0, 0.5, 1.0, 2.0):
        volume.update(make_hand(fingers=THREE), t)
    assert not system.named("mute")


def test_a_shorter_hold_or_losing_the_hand_cancels_the_mute(system, make_hand):
    volume = VolumeController(system)
    mute_ready(volume, make_hand, system)
    volume.update(make_hand(fingers=THREE), 0.0)
    volume.update(make_hand(fingers=(0, 1, 0, 0, 0)), 0.5)
    volume.update(make_hand(fingers=THREE), 0.6)
    volume.update(None, 1.0)
    volume.update(make_hand(fingers=THREE), 1.1)
    volume.update(make_hand(fingers=THREE), 1.7)
    assert not system.named("mute")


def test_mute_starts_from_the_real_state_and_is_unavailable_when_the_computer_cannot_tell(system, make_hand):
    system.muted = True
    volume = VolumeController(system)
    volume.activate()
    assert volume.update(None, 0)["muted"] is True

    class NoMute:
        def get_volume(self):
            return 0.5

        def set_volume(self, level):
            pass

    volume = VolumeController(NoMute())
    volume.activate()
    state = volume.update(make_hand(fingers=THREE), 0)
    assert state["muted"] is None and state["mute_progress"] == 0.0


def test_volume_speed_setting(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    volume.configure(speed=100)
    volume.update(make_hand(pinch=pinch_for(0.5)), 0.0)
    levels = run_volume(volume, make_hand, 1.4, 0.4, start=0.03)
    assert 0.5 + 0.35 <= levels[-1] <= 0.5 + 0.44
    for bad in (5, 500, "fast", True):
        with pytest.raises(ValueError):
            volume.configure(speed=bad)


# --- zoom -----------------------------------------------------------------------------
def test_zoom_does_not_jump_to_where_the_hand_is_when_the_mode_starts(system, make_hand):
    zoom = ZoomController(system)
    zoom.activate()
    for t in range(5):
        state = zoom.update(make_hand(pinch=1.4), t / 30)      # wide hand = 5x, the screen is at 1x
    assert state["engaged"] is False and state["steps"] == 1 and not system.named("zoom")


def test_zoom_changes_the_screen_in_whole_steps_and_not_on_every_frame(system, make_hand):
    zoom = ZoomController(system)
    zoom.activate()
    zoom.update(make_hand(pinch=0.25), 0)                      # closed pinch = 1x, where the screen is
    for t in range(1, 4):
        zoom.update(make_hand(pinch=1.4), t / 30)
    assert [c[1] for c in system.named("zoom")] == [2, 3]      # not once per frame


def test_zoom_takes_hold_when_the_hand_sweeps_across_the_current_zoom(system, make_hand):
    zoom = ZoomController(system)
    zoom.activate()
    assert zoom.update(make_hand(pinch=1.4), 0)["engaged"] is False      # 5x asked, 1x shown: far
    assert zoom.update(make_hand(pinch=0.25), 0.03)["engaged"] is True   # 1x asked: it takes hold


def test_zoom_is_locked_by_the_pinky(system, make_hand):
    zoom = ZoomController(system)
    zoom.activate()
    zoom.update(make_hand(fingers=(0, 1, 0, 0, 1), pinch=0.25), 0)
    assert zoom.level == 1.0 and not system.named("zoom")
    zoom.update(make_hand(pinch=0.25), 0.03)
    zoom.update(make_hand(fingers=(0, 1, 0, 0, 1), pinch=1.4), 0.06)
    assert zoom.update(make_hand(pinch=1.4), 0.09)["engaged"] is False   # unlocked far away: must pick up again


def test_zoom_needs_a_new_pickup_after_losing_the_hand_or_entering_again(system, make_hand):
    zoom = ZoomController(system)
    zoom.activate()
    assert zoom.update(make_hand(pinch=0.25), 0)["engaged"] is True
    zoom.update(None, 0.03)
    assert zoom.update(make_hand(pinch=1.4), 0.06)["engaged"] is False
    zoom.update(make_hand(pinch=0.25), 0.09)
    zoom.activate()
    assert zoom.update(make_hand(pinch=1.4), 0.12)["engaged"] is False


def test_the_strongest_zoom_setting_limits_the_screen_and_lowers_an_existing_zoom(system, make_hand):
    zoom = ZoomController(system)
    zoom.activate()
    zoom.configure(max_zoom=3)
    zoom.update(make_hand(pinch=0.25), 0)
    for t in range(1, 40):
        zoom.update(make_hand(pinch=1.4), t / 30)
    assert max(c[1] for c in system.named("zoom")) == 3
    zoom.configure(max_zoom=2)
    assert zoom.steps == 2 and system.named("zoom")[-1] == ("zoom", 2)
    with pytest.raises(ValueError):
        zoom.configure(max_zoom=9)


def test_zoom_reset_gives_the_screen_back(system, make_hand):
    zoom = ZoomController(system)
    zoom.activate()
    zoom.update(make_hand(pinch=0.25), 0)
    zoom.update(make_hand(pinch=1.4), 0.03)
    zoom.reset()
    assert zoom.level == 1.0 and zoom.steps == 1 and system.named("reset_zoom")
    assert zoom.update(make_hand(pinch=1.4), 0.06)["engaged"] is False   # the reset starts over, too


def test_zoom_works_without_a_system_object(make_hand):
    zoom = ZoomController()
    zoom.update(make_hand(pinch=0.25), 0)
    state = zoom.update(make_hand(pinch=1.4), 0.03)
    assert state["steps"] == 2 and state["engaged"] is True
    zoom.reset()


# --- media ----------------------------------------------------------------------------
PALM, INDEX, PEACE, OTHER = (0, 1, 1, 1, 1), (0, 1, 0, 0, 0), (0, 1, 1, 0, 0), (0, 0, 1, 0, 0)


def ready_media(system, make_hand, **kwargs):
    """A media control that has already seen the hand in a shape that is not a command."""
    media = MediaController(system, **kwargs)
    media.update(make_hand(fingers=OTHER), -1.0)
    return media


def test_media_needs_the_shape_to_be_held(system, make_hand):
    media = ready_media(system, make_hand)
    assert media.update(make_hand(fingers=PALM), 0.0)["progress"] == 0
    assert 0.4 < media.update(make_hand(fingers=PALM), 0.35)["progress"] < 0.6
    assert not system.named("key")
    state = media.update(make_hand(fingers=PALM), 0.7)
    assert system.named("key") == [("key", "playpause")]
    assert state["message"] == "Play/Pause"


def test_media_ignores_a_shape_that_is_already_held_when_the_mode_starts(system, make_hand):
    media = MediaController(system)
    media.activate()
    for t in (0.0, 0.5, 0.8, 1.5, 3.0):
        assert media.update(make_hand(fingers=PALM), t)["progress"] == 0
    assert not system.named("key")
    media.update(make_hand(fingers=OTHER), 3.1)                       # a different shape...
    media.update(make_hand(fingers=PALM), 3.2)                        # ...then it counts
    media.update(make_hand(fingers=PALM), 3.95)
    assert len(system.named("key")) == 1


def test_media_having_no_hand_does_not_count_as_a_fresh_gesture(system, make_hand):
    media = MediaController(system)
    media.activate()
    media.update(make_hand(fingers=PALM), 0.0)
    media.update(None, 0.2)
    media.update(make_hand(fingers=PALM), 0.3)
    media.update(make_hand(fingers=PALM), 1.2)
    assert not system.named("key")


def test_media_waits_before_it_can_fire_again(system, make_hand):
    media = ready_media(system, make_hand)
    hand = make_hand(fingers=PALM)
    for t in (0.0, 0.7, 1.0, 1.5, 2.0):
        media.update(hand, t)
    assert len(system.named("key")) == 1                 # cooldown is 1.5 s after the first
    media.update(hand, 2.3)
    media.update(hand, 3.0)
    assert len(system.named("key")) == 2


def test_the_media_hold_time_setting(system, make_hand):
    media = ready_media(system, make_hand, cooldown=0)
    media.configure(hold_seconds=0.4)
    media.update(make_hand(fingers=PALM), 0.0)
    media.update(make_hand(fingers=PALM), 0.4)
    assert system.named("key") == [("key", "playpause")]
    for bad in (0.1, 5, "x"):
        with pytest.raises(ValueError):
            media.configure(hold_seconds=bad)


def test_media_next_and_previous(system, make_hand):
    media = ready_media(system, make_hand, cooldown=0)
    for fingers, t in ((INDEX, 0.0), (INDEX, 0.8), (PEACE, 1.0), (PEACE, 1.8)):
        media.update(make_hand(fingers=fingers), t)
    assert [c[1] for c in system.named("key")] == ["nexttrack", "prevtrack"]


def test_media_message_disappears_and_losing_the_hand_cancels(system, make_hand):
    media = ready_media(system, make_hand)
    media.update(make_hand(fingers=PALM), 0.0)
    media.update(make_hand(fingers=PALM), 0.7)
    assert media.update(None, 1.0)["message"] == "Play/Pause"
    assert media.update(None, 2.5)["message"] == ""
    media.update(make_hand(fingers=PALM), 3.0)
    media.update(None, 3.3)                              # hand left: the hold starts over
    media.update(make_hand(fingers=PALM), 3.4)
    media.update(make_hand(fingers=PALM), 3.9)
    assert len(system.named("key")) == 1


def test_keyboard_hover_and_pinch_types_a_letter(make_hand):
    keyboard = VirtualKeyboard(W, frame_h=H)
    over_q = dict(tip=(50, 100))                         # the Q key spans x 30-88, y 70-130
    assert keyboard.update(make_hand(pinch=0.8, **over_q), 0)["hover"] == "Q"
    state = keyboard.update(make_hand(pinch=0.2, **over_q), 0)
    assert state["pressed"] == "Q" and state["text"] == "Q" and state["flash"] == 6
    again = keyboard.update(make_hand(pinch=0.2, **over_q), 0)     # still pinching: no repeat
    assert again["pressed"] is None and again["text"] == "Q"
    keyboard.update(make_hand(pinch=0.8, **over_q), 0)
    assert keyboard.update(make_hand(pinch=0.2, **over_q), 0)["text"] == "QQ"


def test_keyboard_space_and_back(make_hand):
    keyboard = VirtualKeyboard(W, frame_h=H)
    key = {label: ((x1 + x2) // 2, (y1 + y2) // 2) for label, x1, y1, x2, y2 in keyboard.keys}

    def press(label):
        keyboard.update(make_hand(pinch=0.8, tip=key[label]), 0)
        return keyboard.update(make_hand(pinch=0.2, tip=key[label]), 0)

    press("A")
    press("SPACE")
    assert keyboard.text == "A "
    press("BACK")
    assert keyboard.text == "A"


def test_keyboard_pinching_away_from_any_key_types_nothing(make_hand):
    keyboard = VirtualKeyboard(W, frame_h=H)
    keyboard.update(make_hand(pinch=0.8, tip=(5, 300)), 0)
    assert keyboard.update(make_hand(pinch=0.2, tip=(5, 300)), 0)["text"] == ""


def test_keyboard_without_a_hand_has_no_hover(make_hand):
    keyboard = VirtualKeyboard(W, frame_h=H)
    keyboard.update(make_hand(tip=(50, 100)), 0)
    assert keyboard.update(None, 0)["hover"] is None


def test_keyboard_layout_is_in_shares_of_the_picture():
    layout = VirtualKeyboard(W, frame_h=H).layout()
    label, left, top, right, bottom = layout[0]
    assert label == "Q" and (left, top) == (30 / W, 70 / H) and right > left and bottom > top
    assert len(layout) == 26 + 2


# --- draw -----------------------------------------------------------------------------
def test_draw_mode_reports_the_pose_and_sends_undo_after_a_held_fist(make_hand):
    draw = DrawMode()
    assert draw.update(make_hand(fingers=(0, 1, 0, 0, 0)), 0) == {"pose": "pen", "pen": True}
    assert draw.update(None, 0.1)["pose"] == "none"
    fist = make_hand(fingers=(0, 0, 0, 0, 0))
    draw.update(fist, 1.0)
    assert draw.update(fist, 1.8)["events"] == ["undo"]
