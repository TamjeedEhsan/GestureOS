"""The camera + engine service: states, lifecycle, failures, modes, settings, messages."""
import json
import threading
import time

import cv2
import numpy as np
import pytest

import tracking_service
from conftest import wait_for
from tracking_service import (NotRunning, ServiceError, SystemControlDisabled,
                              SystemControlNotAuthorized, TrackingService, UnknownMode)


class Listener:
    """Collects everything the service publishes."""

    def __init__(self, service):
        self.messages, self.frames, self.pictures = [], [], []
        service.events.add_sink(self._events)
        service.preview.add_sink(self._pictures)

    def _events(self, events, latest):
        self.messages += [json.loads(e) for e in events]
        if latest:
            self.frames.append(json.loads(latest))

    def _pictures(self, events, latest):
        if latest:
            self.pictures.append(latest)

    def of(self, kind):
        return [m for m in self.messages if m["type"] == kind]

    def states(self):
        return [m["data"]["state"] for m in self.of("engine_status")]


def running(service):
    service.start()
    assert wait_for(lambda: service.status()["state"] == "running")


# --- start / stop ---------------------------------------------------------------------------------
def test_a_new_service_is_stopped_in_draw_mode_and_disarmed(service):
    status = service.status()
    assert status["state"] == "stopped" and status["mode"] == "draw" and status["armed"] is False
    assert status["frame"] is None and status["error"] is None


def test_start_opens_the_camera_and_reports_the_states_in_order(service, world):
    listener = Listener(service)
    assert service.start() is True
    assert wait_for(lambda: service.status()["state"] == "running")
    status = service.status()
    assert status["frame"] == {"width": 640, "height": 360} and status["started_at"]
    assert listener.states() == ["starting", "running"]
    assert wait_for(lambda: service.status()["hand_present"])


def test_starting_twice_does_not_start_a_second_loop(service, world):
    assert service.start() is True
    assert service.start() is False
    assert wait_for(lambda: service.status()["state"] == "running")
    assert service.start() is False
    assert [t.name for t in threading.enumerate()].count("gestureos-tracking") == 1
    assert world["max_open"] == 1


def test_stop_gives_back_the_camera_and_the_tracker_and_can_be_repeated(service, world):
    running(service)
    assert service.stop() is True
    assert service.status()["state"] == "stopped"
    assert world["released"] and world["tracker_closed"] and world["open_now"] == 0
    assert service.stop() is False


def test_stop_and_start_again_many_times_never_opens_the_camera_twice(service, world):
    for _ in range(4):
        running(service)
        service.stop()
    assert world["max_open"] == 1 and world["open_now"] == 0


def test_a_start_right_after_a_slow_stop_waits_for_the_camera(service, world):
    world["release_delay"] = 0.3
    running(service)
    leaver = threading.Thread(target=service.stop)
    leaver.start()
    time.sleep(0.05)                                         # the old session is shutting down
    with pytest.raises(ServiceError) as caught:
        service.start()                                      # stop() is not finished yet
    assert caught.value.code == "engine_stopping"
    leaver.join()
    running(service)
    assert world["max_open"] == 1


def test_hand_lost_is_sent_when_tracking_stops(service, world):
    listener = Listener(service)
    running(service)
    assert wait_for(lambda: listener.of("hand_detected"))
    service.stop()
    assert listener.of("hand_lost")
    assert listener.states()[-1] == "stopped"


# --- failures -----------------------------------------------------------------------------------------
def test_a_camera_that_cannot_be_opened_is_an_error_that_can_be_retried(service, world):
    world["can_open"] = False
    listener = Listener(service)
    service.start()
    assert wait_for(lambda: service.status()["state"] == "error")
    error = service.status()["error"]
    assert error["code"] == "camera_unavailable" and "Could not open the camera" in error["message"]
    assert listener.of("error")[0]["data"]["code"] == "camera_unavailable"
    assert listener.states()[-1] == "error"
    assert world["open_now"] == 0

    world["can_open"] = True
    assert service.start() is True
    assert wait_for(lambda: service.status()["state"] == "running")
    assert service.status()["error"] is None


def test_the_camera_dying_while_running_is_an_error_and_everything_is_given_back(service, world):
    from camera import CameraError
    running(service)
    world["read_error"] = CameraError("The camera stopped sending frames.")
    assert wait_for(lambda: service.status()["state"] == "error")
    assert service.status()["error"]["code"] == "camera_lost"
    assert wait_for(lambda: world["released"] and world["tracker_closed"])


def test_an_unexpected_crash_is_reported_and_the_camera_is_given_back(service, world):
    world["read_error"] = RuntimeError("driver exploded")
    service.start()
    assert wait_for(lambda: service.status()["state"] == "error")
    error = service.status()["error"]
    assert error["code"] == "engine_failed" and "driver exploded" in error["message"]
    assert wait_for(lambda: world["released"])


def test_an_engine_that_cannot_be_built_gives_the_camera_back(world):
    world["tracker_error"] = RuntimeError("no model")
    service = TrackingService(idle_grace=None)
    service.start()
    try:
        assert wait_for(lambda: service.status()["state"] == "error")
        assert "no model" in service.status()["error"]["message"]
        assert wait_for(lambda: world["released"])
    finally:
        service.shutdown()


def test_an_engine_crash_in_process_is_reported_and_cleaned_up(world):
    closed = []

    class Crashing:
        mode = "draw"
        frames = 0

        def process(self, frame, now):
            self.frames += 1
            if self.frames == 3:
                raise RuntimeError("engine crashed")
            return {"mode": "draw", "armed": False, "hands": [], "fingers": [], "state": {}, "events": []}

        def apply_settings(self, settings):
            pass

        def close(self):
            closed.append(True)

    service = TrackingService(engine_factory=lambda w, h, system: Crashing(), idle_grace=None)
    service.start()
    try:
        assert wait_for(lambda: service.status()["state"] == "error")
        assert "engine crashed" in service.status()["error"]["message"]
        assert wait_for(lambda: closed and world["released"])
    finally:
        service.shutdown()


def test_stopping_after_an_error_clears_it(service, world):
    world["can_open"] = False
    service.start()
    assert wait_for(lambda: service.status()["state"] == "error")
    assert service.stop() is True
    assert service.status()["state"] == "stopped" and service.status()["error"] is None


def test_shutdown_stops_everything_and_refuses_new_starts(service, world):
    running(service)
    service.shutdown()
    assert world["released"] and service.status()["state"] == "stopped"
    with pytest.raises(ServiceError) as caught:
        service.start()
    assert caught.value.code == "shutting_down"


# --- what the page is told ----------------------------------------------------------------------------
def test_frames_carry_landmarks_and_the_pen_state_and_events_are_not_repeated(service, world):
    world["fingers"] = [0, 1, 0, 0, 0]
    listener = Listener(service)
    running(service)
    assert wait_for(lambda: len(listener.frames) >= 3)
    frame = listener.frames[-1]["data"]
    assert len(frame["hands"][0]["landmarks"]) == 21 and frame["hands"][0]["fingers"] == [0, 1, 0, 0, 0]
    assert frame["state"] == {"pose": "pen", "pen": True} and frame["frame"] == {"width": 640, "height": 360}
    assert [m["data"]["event"] for m in listener.of("drawing_event")] == ["pen_down"]
    assert len(listener.of("hand_detected")) == 1 and len(listener.of("gesture_recognized")) == 1


def test_no_hand_means_no_landmark_frames_and_hand_lost_once(service, world):
    listener = Listener(service)
    running(service)
    assert wait_for(lambda: listener.of("hand_detected"))
    world["hand"] = False
    assert wait_for(lambda: listener.of("hand_lost"))
    count = len(listener.frames)
    time.sleep(0.1)
    assert len(listener.frames) == count and len(listener.of("hand_lost")) == 1


def test_holding_a_fist_sends_one_undo(service, world, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(tracking_service.time, "monotonic", lambda: clock[0])
    world["fingers"] = [0, 0, 0, 0, 0]
    listener = Listener(service)
    running(service)
    assert wait_for(lambda: listener.of("hand_detected"))
    clock[0] += 1.0
    assert wait_for(lambda: [m for m in listener.of("drawing_event") if m["data"]["event"] == "undo"])
    clock[0] += 0.2
    time.sleep(0.1)
    assert len([m for m in listener.of("drawing_event") if m["data"]["event"] == "undo"]) == 1


# --- preview --------------------------------------------------------------------------------------------
def test_no_picture_is_made_when_nobody_is_watching(service, world, monkeypatch):
    made = []
    monkeypatch.setattr(TrackingService, "_encode_preview", staticmethod(lambda frame, settings: made.append(1)))
    listener = Listener(service)
    service.preview._sinks = []             # nobody is watching the preview
    running(service)
    assert wait_for(lambda: len(listener.frames) > 3)
    assert made == []                       # so no JPEG was ever made


def test_a_watched_preview_gets_mirrored_jpegs_no_faster_than_the_limit(service, world):
    service.update_settings({"preview_fps": 5})
    listener = Listener(service)
    running(service)
    time.sleep(1.0)
    service.stop()
    assert 2 <= len(listener.pictures) <= 7
    picture = cv2.imdecode(np.frombuffer(listener.pictures[0], np.uint8), 1)
    assert picture.shape == (360, 640, 3)
    assert picture[180, 600].mean() > picture[180, 40].mean()       # mirrored: the bright half is now on the right


def test_the_preview_follows_the_width_and_quality_settings(service, world):
    service.update_settings({"preview_width": 320, "preview_quality": 30})
    listener = Listener(service)
    running(service)
    assert wait_for(lambda: listener.pictures)
    assert cv2.imdecode(np.frombuffer(listener.pictures[0], np.uint8), 1).shape == (180, 320, 3)


def test_the_preview_is_told_when_it_ends(service, world):
    ends = []
    service.preview.add_sink(lambda events, latest: ends.extend(events))
    running(service)
    service.stop()
    assert "end" in ends


# --- modes -----------------------------------------------------------------------------------------------
def test_modes_list_says_what_is_available_and_active(service):
    listing = service.modes()
    assert listing["active"] == "draw"
    by_id = {m["id"]: m for m in listing["modes"]}
    assert list(by_id) == ["draw", "keyboard", "mouse", "volume", "zoom", "media"]
    assert by_id["draw"]["active"] and not by_id["mouse"]["active"]
    assert by_id["mouse"]["requires_system_control"] and by_id["mouse"]["available"]
    assert not by_id["keyboard"]["requires_system_control"]
    assert all(m["name"] and m["description"] for m in listing["modes"])


def test_system_modes_are_unavailable_when_the_agent_has_no_system_control(world):
    service = TrackingService(idle_grace=None)
    assert {m["id"]: m["available"] for m in service.modes()["modes"]}["mouse"] is False
    assert {m["id"]: m["available"] for m in service.modes()["modes"]}["keyboard"] is True


def test_modes_can_only_change_while_running(service):
    with pytest.raises(NotRunning):
        service.activate_mode("keyboard")
    with pytest.raises(NotRunning):
        service.deactivate_mode("keyboard")


def test_activating_and_deactivating_a_mode(service, world):
    listener = Listener(service)
    running(service)
    assert service.activate_mode("keyboard") is True
    assert service.status()["mode"] == "keyboard" and service.status()["armed"] is False
    assert service.activate_mode("keyboard") is False
    assert listener.of("mode_changed")[-1]["data"] == {"mode": "keyboard", "previous": "draw", "armed": False}
    assert service.deactivate_mode("keyboard") is True
    assert service.status()["mode"] == "draw"
    assert wait_for(lambda: listener.frames and listener.frames[-1]["data"]["mode"] == "draw")


def test_bad_mode_requests_are_refused(service, world):
    running(service)
    with pytest.raises(UnknownMode):
        service.activate_mode("fly")
    with pytest.raises(UnknownMode):
        service.deactivate_mode("fly")
    with pytest.raises(ServiceError) as caught:
        service.deactivate_mode("draw")
    assert caught.value.code == "default_mode"
    with pytest.raises(ServiceError) as caught:
        service.deactivate_mode("keyboard")
    assert caught.value.code == "mode_not_active"


def test_system_modes_need_authorization_and_arm_the_controls(service, world, system):
    running(service)
    with pytest.raises(SystemControlNotAuthorized):
        service.activate_mode("mouse")
    assert service.status()["mode"] == "draw" and service.status()["armed"] is False
    assert service.activate_mode("mouse", allow_system=True) is True
    assert service.status()["mode"] == "mouse" and service.status()["armed"] is True
    assert wait_for(lambda: system.named("move"))                  # the mouse really is being moved
    service.activate_mode("draw")
    assert service.status()["armed"] is False
    count = len(system.named("move"))
    time.sleep(0.1)
    assert len(system.named("move")) == count                        # and stops moving


def test_a_mode_that_fails_to_start_leaves_the_engine_as_it_was(service, world, system, monkeypatch):
    def broken():
        raise RuntimeError("no audio device")
    monkeypatch.setattr(system, "get_volume", broken)
    running(service)
    service.activate_mode("keyboard")
    with pytest.raises(ServiceError) as caught:
        service.activate_mode("volume", allow_system=True)
    assert caught.value.code == "mode_unavailable" and "no audio device" in caught.value.text
    assert service.status()["mode"] == "keyboard" and service.status()["armed"] is False
    assert service.activate_mode("zoom", allow_system=True) is True          # and it still works


def test_system_modes_are_refused_by_an_agent_without_system_control(world):
    service = TrackingService(idle_grace=None)
    running(service)
    try:
        with pytest.raises(SystemControlDisabled):
            service.activate_mode("mouse", allow_system=True)
    finally:
        service.shutdown()


def test_stopping_always_returns_to_draw_and_gives_the_screen_back(service, world, system):
    listener = Listener(service)
    running(service)
    service.activate_mode("zoom", allow_system=True)
    service.stop()
    assert service.status()["mode"] == "draw" and service.status()["armed"] is False
    assert system.named("reset_zoom")
    assert listener.of("mode_changed")[-1]["data"]["mode"] == "draw"
    running(service)
    assert service.status()["mode"] == "draw"


def test_a_fist_held_in_a_system_mode_is_an_emergency_stop_that_tells_every_page(service, world, system, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(tracking_service.time, "monotonic", lambda: clock[0])
    listener = Listener(service)
    running(service)
    service.activate_mode("zoom", allow_system=True)
    world["fingers"] = [0, 0, 0, 0, 0]
    assert wait_for(lambda: listener.of("hand_detected"))
    time.sleep(0.15)                                                 # pictures with the fist at time 100
    clock[0] += 1.0
    time.sleep(0.15)
    assert service.status()["mode"] == "zoom"                        # one second of fist is not enough
    clock[0] += 1.2
    assert wait_for(lambda: service.status()["mode"] == "draw")
    assert service.status()["armed"] is False and service.status()["state"] == "running"   # tracking goes on
    changed = [m["data"] for m in listener.of("mode_changed") if m["data"]["mode"] == "draw"]
    assert changed == [{"mode": "draw", "previous": "zoom", "armed": False, "reason": "emergency_stop"}]
    assert system.named("reset_zoom")
    assert not [m for m in listener.of("drawing_event") if m["data"]["event"] == "emergency_stop"]
    clock[0] += 0.1
    time.sleep(0.1)
    assert len(listener.of("mode_changed")) == 2                     # activate + emergency stop, no repeats
    assert service.activate_mode("zoom", allow_system=True) is True  # and a system mode can start again


def test_a_fist_in_draw_mode_is_never_an_emergency_stop(service, world, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(tracking_service.time, "monotonic", lambda: clock[0])
    world["fingers"] = [0, 0, 0, 0, 0]
    listener = Listener(service)
    running(service)
    assert wait_for(lambda: listener.of("hand_detected"))
    for _ in range(6):
        clock[0] += 1.0
        time.sleep(0.05)
    assert service.status()["mode"] == "draw" and not listener.of("mode_changed")


def test_revoking_system_control_returns_to_draw(service, world, system):
    running(service)
    service.activate_mode("volume", allow_system=True)
    service.revoke_system_control()
    assert service.status()["mode"] == "draw" and service.status()["armed"] is False
    service.revoke_system_control()                                  # nothing to do the second time
    service.stop()
    service.revoke_system_control()                                  # and no failure when stopped


def test_an_error_while_a_system_mode_is_active_drops_back_to_draw(service, world, system):
    running(service)
    service.activate_mode("zoom", allow_system=True)
    world["read_error"] = RuntimeError("driver exploded")
    assert wait_for(lambda: service.status()["state"] == "error")
    assert service.status()["mode"] == "draw" and service.status()["armed"] is False
    assert wait_for(lambda: world["released"])


# --- settings -------------------------------------------------------------------------------------------
def test_settings_have_defaults_and_can_be_changed(service):
    assert service.settings() == {"camera_index": 0, "preview_quality": 75, "preview_width": 1280, "preview_fps": 30}
    assert service.update_settings({"preview_quality": 50})["preview_quality"] == 50
    assert service.settings()["preview_quality"] == 50


def test_the_camera_can_only_be_changed_while_stopped(service, world):
    assert service.update_settings({"camera_index": 1})["camera_index"] == 1
    running(service)
    with pytest.raises(ServiceError) as caught:
        service.update_settings({"camera_index": 2})
    assert caught.value.code == "engine_running"
    assert service.update_settings({"camera_index": 1})["camera_index"] == 1      # not a change
    service.update_settings({"preview_quality": 40})                                # others are fine live


# --- nobody watching ---------------------------------------------------------------------------------------
def test_the_camera_switches_itself_off_when_nobody_is_connected(world):
    service = TrackingService(idle_grace=0.2)
    try:
        service.start()
        assert wait_for(lambda: service.status()["state"] == "stopped", 3)
        assert world["released"]
    finally:
        service.shutdown()


def test_a_connected_page_keeps_the_camera_on_and_leaving_switches_it_off(world):
    service = TrackingService(idle_grace=0.2)
    try:
        service.client_connected()
        service.start()
        time.sleep(0.5)
        assert service.status()["state"] == "running"
        service.client_connected()
        service.client_disconnected()
        time.sleep(0.4)
        assert service.status()["state"] == "running"         # one page is still there
        service.client_disconnected()
        assert wait_for(lambda: service.status()["state"] == "stopped", 3)
    finally:
        service.shutdown()


def test_reconnecting_within_the_grace_time_keeps_tracking(world):
    service = TrackingService(idle_grace=0.5)
    try:
        service.client_connected()
        service.start()
        service.client_disconnected()                          # a page reload
        time.sleep(0.2)
        service.client_connected()
        time.sleep(0.6)
        assert service.status()["state"] == "running"
    finally:
        service.shutdown()


# --- Phase 6: mode descriptions, capabilities, settings, keyboard exit ---------------------------------------
def test_every_mode_describes_its_gestures_notes_and_settings(service):
    by_id = {m["id"]: m for m in service.modes()["modes"]}
    for mode in by_id.values():
        assert mode["gestures"] and all(len(pair) == 2 and all(pair) for pair in mode["gestures"])
        assert set(mode) >= {"notes", "available", "unavailable_reason", "has_settings"}
    assert by_id["mouse"]["has_settings"] and not by_id["draw"]["has_settings"] and not by_id["keyboard"]["has_settings"]
    assert any(action == "Drag" for _, action in by_id["mouse"]["gestures"])
    assert any(action == "Scroll" for _, action in by_id["mouse"]["gestures"])
    assert any(action == "Mute or unmute" for _, action in by_id["volume"]["gestures"])
    assert "GestureOS only" in by_id["keyboard"]["notes"]
    assert "layout" not in by_id["keyboard"]                                  # nothing to lay out until it runs


def test_the_keyboard_layout_is_sent_while_tracking_runs(service, world):
    running(service)
    keyboard = next(m for m in service.modes()["modes"] if m["id"] == "keyboard")
    assert len(keyboard["layout"]) == 28 and all(len(key) == 5 for key in keyboard["layout"])
    assert all(0 <= v <= 1 for key in keyboard["layout"] for v in key[1:])


class LimitedSystem:
    """A computer where only some modes work."""

    def __init__(self, system, caps):
        self._system, self._caps = system, caps

    def capabilities(self):
        return self._caps

    def __getattr__(self, name):
        return getattr(self._system, name)


def test_modes_that_do_not_work_on_this_computer_say_why_and_cannot_be_started(world, system):
    caps = {"mouse": (True, ""), "media": (True, ""), "volume": (False, "This mode only works on Windows."),
            "zoom": (False, "This mode only works on Windows.")}
    service = TrackingService(system=LimitedSystem(system, caps), idle_grace=None)
    try:
        by_id = {m["id"]: m for m in service.modes()["modes"]}
        assert by_id["volume"]["available"] is False and "Windows" in by_id["volume"]["unavailable_reason"]
        assert by_id["mouse"]["available"] is True and by_id["mouse"]["unavailable_reason"] == ""
        running(service)
        with pytest.raises(ServiceError) as caught:
            service.activate_mode("volume", allow_system=True)
        assert caught.value.code == "mode_unavailable" and "Windows" in caught.value.text
        assert service.status()["mode"] == "draw" and service.status()["armed"] is False
        assert service.activate_mode("mouse", allow_system=True) is True
    finally:
        service.shutdown()


def test_the_agent_without_system_control_says_so_for_every_computer_mode(world):
    service = TrackingService(idle_grace=None)
    try:
        for mode in service.modes()["modes"]:
            if mode["requires_system_control"]:
                assert mode["available"] is False and "--allow-system-control" in mode["unavailable_reason"]
    finally:
        service.shutdown()


def test_mode_settings_list_the_fields_and_current_values(service):
    settings = service.mode_settings()
    assert set(settings) == {"mouse", "volume", "zoom", "media"}
    assert settings["mouse"]["values"]["sensitivity"] == 1.0
    assert {f["name"] for f in settings["mouse"]["fields"]} == set(settings["mouse"]["values"])


def test_settings_changed_while_stopped_are_kept_and_given_to_the_next_engine(service, world):
    assert service.update_mode_settings("mouse", {"sensitivity": 1.7, "smoothing": 9}) == {
        "sensitivity": 1.7, "smoothing": 9, "scroll_speed": 5, "click_cooldown": 0.4, "drag_hold": 0.5}
    running(service)
    assert service._engine.controls["mouse"].sensitivity == 1.7
    service.stop()
    running(service)                                                          # a new engine, the same settings
    assert service._engine.controls["mouse"].smoothing == 9


def test_settings_changed_while_running_reach_the_live_control(service, world):
    running(service)
    service.update_mode_settings("volume", {"speed": 80})
    assert service._engine.controls["volume"].max_rate == 0.8
    assert service.mode_settings()["volume"]["values"] == {"speed": 80}


@pytest.mark.parametrize("mode,changes", [("mouse", {"sensitivity": 9}), ("mouse", {"nope": 1}), ("draw", {"x": 1})])
def test_bad_settings_are_refused_and_nothing_changes(service, mode, changes):
    before = service.mode_settings()
    with pytest.raises(ServiceError) as caught:
        service.update_mode_settings(mode, changes)
    assert caught.value.code == "invalid_request"
    assert service.mode_settings() == before
    with pytest.raises(UnknownMode):
        service.update_mode_settings("dance", {})


def test_a_fist_held_in_keyboard_mode_leaves_it_and_tells_the_pages(service, world, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(tracking_service.time, "monotonic", lambda: clock[0])
    listener = Listener(service)
    running(service)
    service.activate_mode("keyboard")
    world["fingers"] = [0, 0, 0, 0, 0]
    assert wait_for(lambda: listener.of("hand_detected"))
    time.sleep(0.15)
    clock[0] += 1.6
    assert wait_for(lambda: service.status()["mode"] == "draw")
    changed = [m["data"] for m in listener.of("mode_changed") if m["data"]["mode"] == "draw"]
    assert changed == [{"mode": "draw", "previous": "keyboard", "armed": False, "reason": "exit_mode"}]
    assert service.status()["state"] == "running"


def test_only_one_mode_is_ever_active_in_the_service(service, world, system):
    running(service)
    for mode in ("mouse", "volume", "keyboard", "zoom", "media", "mouse", "draw"):
        service.activate_mode(mode, allow_system=True)
        listing = service.modes()["modes"]
        assert [m["id"] for m in listing if m["active"]] == [mode]
        assert service.status()["mode"] == mode
