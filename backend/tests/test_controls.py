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
    mouse.update(pinch, 0)
    mouse.update(pinch, 0.1)
    assert len(system.named("click")) == 1 and not system.named("move")
    mouse.update(open_hand, 0.2)
    mouse.update(pinch, 0.3)
    assert len(system.named("click")) == 2


def test_mouse_does_nothing_without_a_hand(system):
    mouse = MouseController(W, H, system)
    mouse.activate()
    assert mouse.update(None, 0)["pinching"] is False
    assert system.calls == []


# --- volume ---------------------------------------------------------------------------
def test_volume_follows_the_pinch_distance(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    assert volume.level == 0.5                           # starts from the real volume
    state = volume.update(make_hand(pinch=1.4), 0)       # fingers wide apart = loud
    assert abs(state["level"] - 0.65) < 1e-9
    assert system.named("volume")[-1][1] == state["level"]


def test_volume_is_locked_by_the_pinky(system, make_hand):
    volume = VolumeController(system)
    volume.activate()
    state = volume.update(make_hand(fingers=(0, 1, 0, 0, 1), pinch=1.4), 0)
    assert state["locked"] is True and not system.named("volume")


def test_volume_without_a_hand_changes_nothing(system):
    volume = VolumeController(system)
    volume.activate()
    state = volume.update(None, 0)
    assert state["ratio"] is None and not system.named("volume")


# --- zoom -----------------------------------------------------------------------------
def test_zoom_changes_the_screen_in_whole_steps_and_not_on_every_frame(system, make_hand):
    zoom = ZoomController(system)
    wide = make_hand(pinch=1.4)
    for _ in range(3):
        zoom.update(wide, 0)
    assert [c[1] for c in system.named("zoom")] == [2, 3]    # not once per frame


def test_zoom_is_locked_by_the_pinky(system, make_hand):
    zoom = ZoomController(system)
    zoom.update(make_hand(fingers=(0, 1, 0, 0, 1), pinch=1.4), 0)
    assert zoom.level == 1.0 and not system.named("zoom")


def test_zoom_reset_gives_the_screen_back(system, make_hand):
    zoom = ZoomController(system)
    zoom.update(make_hand(pinch=1.4), 0)
    zoom.reset()
    assert zoom.level == 1.0 and zoom.steps == 1 and system.named("reset_zoom")


def test_zoom_works_without_a_system_object(make_hand):
    zoom = ZoomController()
    assert zoom.update(make_hand(pinch=1.4), 0)["steps"] == 2
    zoom.reset()


# --- media ----------------------------------------------------------------------------
PALM, INDEX, PEACE = (0, 1, 1, 1, 1), (0, 1, 0, 0, 0), (0, 1, 1, 0, 0)


def test_media_needs_the_shape_to_be_held(system, make_hand):
    media = MediaController(system)
    assert media.update(make_hand(fingers=PALM), 0.0)["progress"] == 0
    assert 0.4 < media.update(make_hand(fingers=PALM), 0.35)["progress"] < 0.6
    assert not system.named("key")
    state = media.update(make_hand(fingers=PALM), 0.7)
    assert system.named("key") == [("key", "playpause")]
    assert state["message"] == "Play/Pause"


def test_media_waits_before_it_can_fire_again(system, make_hand):
    media = MediaController(system)
    hand = make_hand(fingers=PALM)
    for t in (0.0, 0.7, 1.0, 1.5, 2.0):
        media.update(hand, t)
    assert len(system.named("key")) == 1                 # cooldown is 1.5 s after the first
    media.update(hand, 2.3)
    media.update(hand, 3.0)
    assert len(system.named("key")) == 2


def test_media_next_and_previous(system, make_hand):
    media = MediaController(system, cooldown=0)
    for fingers, t in ((INDEX, 0.0), (INDEX, 0.8), (PEACE, 1.0), (PEACE, 1.8)):
        media.update(make_hand(fingers=fingers), t)
    assert [c[1] for c in system.named("key")] == ["nexttrack", "prevtrack"]


def test_media_message_disappears_and_losing_the_hand_cancels(system, make_hand):
    media = MediaController(system)
    media.update(make_hand(fingers=PALM), 0.0)
    media.update(make_hand(fingers=PALM), 0.7)
    assert media.update(None, 1.0)["message"] == "Play/Pause"
    assert media.update(None, 2.5)["message"] == ""
    media.update(make_hand(fingers=PALM), 3.0)
    media.update(None, 3.3)                              # hand left: the hold starts over
    media.update(make_hand(fingers=PALM), 3.4)
    media.update(make_hand(fingers=PALM), 3.9)
    assert len(system.named("key")) == 1


# --- keyboard -------------------------------------------------------------------------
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
