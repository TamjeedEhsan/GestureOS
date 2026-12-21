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


def test_mouse_clicks_once_per_pinch_and_does_not_move_while_pinching(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    pinch, open_hand = make_hand(pinch=0.2), make_hand(pinch=0.8)
    mouse.update(open_hand, -0.1)                        # the hand has been seen open: clicking is allowed
    system.calls.clear()
    mouse.update(pinch, 0)
    mouse.update(pinch, 0.1)
    assert len(system.named("click")) == 1 and not system.named("move")
    mouse.update(open_hand, 0.2)
    mouse.update(pinch, 0.3)
    assert len(system.named("click")) == 2


def test_mouse_does_not_click_for_a_pinch_that_was_already_closed_when_the_mode_started(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    pinch, open_hand = make_hand(pinch=0.2), make_hand(pinch=0.8)
    for t in (0, 0.1, 0.2):
        mouse.update(pinch, t)
    assert not system.named("click")                     # still pinching: nothing
    mouse.update(open_hand, 0.3)
    mouse.update(pinch, 0.4)
    assert len(system.named("click")) == 1               # a new pinch is a click


def test_mouse_needs_the_hand_to_be_seen_open_again_after_activate(system, make_hand):
    mouse = MouseController(W, H, system)
    mouse.activate()
    mouse.update(make_hand(pinch=0.8), 0)
    mouse.activate()                                     # the mode starts again
    mouse.update(make_hand(pinch=0.2), 1)
    assert not system.named("click")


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
