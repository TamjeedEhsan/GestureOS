import json

import numpy as np
import pytest
from pydantic import ValidationError

from protocol import (MAX_CLIENT_MESSAGE_BYTES, FrameTranslator, ProtocolError, SettingsUpdate,
                      encode, message, parse_client_message)

HAND = [[0.5, 0.5]] * 21
TIP = [0.25, 0.75]


def result(hands=1, mode="draw", state=None, events=(), fingers=(0, 1, 0, 0, 0)):
    points = [list(p) for p in HAND]
    points[8] = TIP
    return {"mode": mode, "armed": False, "hands": [points] * hands,
            "fingers": [list(fingers)] * hands, "state": state if state is not None else {}, "events": list(events)}


def kinds(events):
    return [(e["type"], e["data"].get("event")) if e["type"] == "drawing_event" else e["type"] for e in events]


def test_messages_have_type_timestamp_and_data():
    msg = message("hand_lost", {"hand_id": 0})
    assert set(msg) == {"type", "timestamp", "data"} and isinstance(msg["timestamp"], int)
    assert message("x", timestamp=5)["timestamp"] == 5


def test_numpy_numbers_can_be_encoded():
    text = encode(message("x", {"a": np.float64(0.5), "b": np.int64(3), "c": np.bool_(True)}))
    assert json.loads(text)["data"] == {"a": 0.5, "b": 3, "c": True}
    with pytest.raises(TypeError):
        encode({"x": object()})


# --- the page's messages ----------------------------------------------------------------------
def test_good_client_messages_are_accepted():
    assert parse_client_message('{"type":"ping","id":7}').id == 7
    assert parse_client_message('{"type":"auth","data":{"token":"abc"}}').type == "auth"


@pytest.mark.parametrize("text,code", [
    ("not json", "invalid_json"),
    ("[1,2]", "invalid_message"),
    ('{"type":5}', "invalid_message"),
    ('{"nothing":1}', "invalid_message"),
    ('{"type":"shell","data":{"cmd":"dir"}}', "unsupported_message"),
    ('{"type":"start"}', "unsupported_message"),
    ('{"type":"ping","extra":1}', "invalid_message"),
    ('{"type":"ping","data":"x"}', "invalid_message"),
    ('{"type":"auth","data":{}}', "invalid_message"),
    ('{"type":"auth","data":{"token":""}}', "invalid_message"),
    ('{"type":"auth","data":{"token":"a","more":1}}', "invalid_message"),
    ('{"type":"ping","pad":"' + "x" * MAX_CLIENT_MESSAGE_BYTES + '"}', "message_too_large"),
])
def test_bad_client_messages_are_refused_with_a_code(text, code):
    with pytest.raises(ProtocolError) as caught:
        parse_client_message(text)
    assert caught.value.code == code


def test_a_long_unknown_type_is_not_echoed_in_full():
    with pytest.raises(ProtocolError) as caught:
        parse_client_message(json.dumps({"type": "z" * 400}))
    assert len(caught.value.text) < 100


# --- settings ------------------------------------------------------------------------------------
def test_settings_accept_known_values_in_range_and_nothing_else():
    assert SettingsUpdate(preview_quality=60).changes() == {"preview_quality": 60}
    assert SettingsUpdate().changes() == {}
    for bad in ({"preview_quality": 5}, {"preview_quality": 101}, {"preview_fps": 0}, {"camera_index": -1},
                {"preview_width": 99999}, {"mirror": True}, {"preview_quality": "high"}):
        with pytest.raises(ValidationError):
            SettingsUpdate(**bad)


# --- engine results -> messages -------------------------------------------------------------------
def test_a_new_hand_gives_hand_detected_gesture_and_landmarks():
    translator = FrameTranslator()
    events, frame = translator.translate(result(state={"pose": "idle", "pen": False}), (640, 360))
    assert kinds(events) == ["hand_detected", "gesture_recognized"]
    assert events[0]["data"] == {"hand_id": 0}
    assert events[1]["data"] == {"hand_id": 0, "gesture": "idle", "previous": None}
    data = frame["data"]
    assert frame["type"] == "hand_landmarks" and data["frame"] == {"width": 640, "height": 360}
    assert data["hands"][0]["hand_id"] == 0 and len(data["hands"][0]["landmarks"]) == 21
    assert data["hands"][0]["fingers"] == [0, 1, 0, 0, 0]
    assert data["mode"] == "draw" and data["state"] == {"pose": "idle", "pen": False}


def test_nothing_is_repeated_while_nothing_changes():
    translator = FrameTranslator()
    translator.translate(result(state={"pose": "idle", "pen": False}), (4, 4))
    events, frame = translator.translate(result(state={"pose": "idle", "pen": False}), (4, 4))
    assert events == [] and frame is not None


def test_losing_the_hand_gives_hand_lost_and_no_frame():
    translator = FrameTranslator()
    translator.translate(result(state={"pose": "idle", "pen": False}), (4, 4))
    events, frame = translator.translate(result(hands=0, state={"pose": "none", "pen": False}), (4, 4))
    assert kinds(events) == ["hand_lost"] and frame is None
    events, _ = translator.translate(result(hands=0, state={"pose": "none", "pen": False}), (4, 4))
    assert events == []
    events, _ = translator.translate(result(state={"pose": "idle", "pen": False}), (4, 4))
    assert kinds(events) == ["hand_detected", "gesture_recognized"]     # recognised again after a gap


def test_the_pen_going_down_and_up_are_drawing_events_with_the_fingertip():
    translator = FrameTranslator()
    down, _ = translator.translate(result(state={"pose": "pen", "pen": True}), (4, 4))
    assert ("drawing_event", "pen_down") in kinds(down)
    pen_down = next(e for e in down if e["type"] == "drawing_event")
    assert pen_down["data"]["point"] == TIP
    again, _ = translator.translate(result(state={"pose": "pen", "pen": True}), (4, 4))
    assert again == []
    up, _ = translator.translate(result(state={"pose": "lift", "pen": False}), (4, 4))
    assert kinds(up) == ["gesture_recognized", ("drawing_event", "pen_up")]


def test_losing_the_hand_with_the_pen_down_lifts_the_pen_first():
    translator = FrameTranslator()
    translator.translate(result(state={"pose": "pen", "pen": True}), (4, 4))
    events, _ = translator.translate(result(hands=0, state={"pose": "none", "pen": False}), (4, 4))
    assert kinds(events) == [("drawing_event", "pen_up"), "hand_lost"]
    assert events[0]["data"]["point"] == TIP


def test_leaving_draw_mode_lifts_the_pen():
    translator = FrameTranslator()
    translator.translate(result(state={"pose": "pen", "pen": True}), (4, 4))
    events, _ = translator.translate(result(mode="keyboard", state={"hover": None}), (4, 4))
    assert ("drawing_event", "pen_up") in kinds(events)


def test_undo_and_redo_become_drawing_events_and_unknown_commands_are_ignored():
    translator = FrameTranslator()
    events, _ = translator.translate(result(state={"pose": "fist", "pen": False}, events=["undo", "teleport"]), (4, 4))
    assert [e["data"] for e in events if e["type"] == "drawing_event"] == [{"event": "undo"}]


def test_other_modes_report_their_gesture_and_state_but_never_a_pen():
    translator = FrameTranslator()
    events, frame = translator.translate(result(mode="media", state={"gesture": "Play/Pause", "progress": 0.4}), (4, 4))
    assert ("gesture_recognized" in kinds(events)) and not any(k == ("drawing_event", "pen_down") for k in kinds(events))
    assert frame["data"]["state"]["progress"] == 0.4


def test_a_control_error_is_reported_once():
    translator = FrameTranslator()
    first, _ = translator.translate(result(mode="volume", state={"error": "no audio device"}), (4, 4))
    second, _ = translator.translate(result(mode="volume", state={"error": "no audio device"}), (4, 4))
    errors = [e for e in first if e["type"] == "error"]
    assert errors and errors[0]["data"]["code"] == "mode_error" and errors[0]["data"]["message"] == "no audio device"
    assert not [e for e in second if e["type"] == "error"]


def test_landmarks_are_rounded_to_keep_messages_small():
    translator = FrameTranslator()
    raw = result(state={"pose": "idle", "pen": False})
    raw["hands"] = [[[0.123456789, 0.987654321]] * 21]
    _, frame = translator.translate(raw, (4, 4))
    assert frame["data"]["hands"][0]["landmarks"][0] == [0.1235, 0.9877]


def test_two_hands_get_ids_and_one_message():
    translator = FrameTranslator()
    events, frame = translator.translate(result(hands=2, state={"pose": "idle", "pen": False}), (4, 4))
    assert [e["data"]["hand_id"] for e in events if e["type"] == "hand_detected"] == [0, 1]
    assert [h["hand_id"] for h in frame["data"]["hands"]] == [0, 1]


def test_closing_says_what_stopped():
    translator = FrameTranslator()
    translator.translate(result(state={"pose": "pen", "pen": True}), (4, 4))
    assert kinds(translator.close()) == [("drawing_event", "pen_up"), "hand_lost"]
    assert translator.close() == []
