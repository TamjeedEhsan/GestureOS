"""Runs the camera and the gesture engine, and tells everyone what happens.

This is the only place that owns the webcam. It does not know about HTTP or WebSockets: the web
layer (server.py) calls its methods and listens to its two hubs:

    service.events    messages for the page (hand_detected, drawing_event, engine_status, ...)
    service.preview   the camera picture as JPEG bytes, made only while someone is watching it

States:  stopped -> starting -> running -> stopping -> stopped
                       \\-> error (the camera or engine failed; start again to retry)
"""
import dataclasses
import logging
import threading
import time

import cv2

import mode_settings
from camera import Camera, CameraError
from engine import MODES, SYSTEM_MODES, Engine
from event_hub import EventHub
from protocol import FrameTranslator, encode, error_message, message, now_ms

logger = logging.getLogger(__name__)

WIDTH, HEIGHT = 1280, 720
DEVICE_WAIT_SECONDS = 5      # how long a new session waits for the old one to give the camera back
STOP_WAIT_SECONDS = 3
DEFAULT_MODE = "draw"

# The hand shapes that control each mode, for the page and the docs (docs/MODES.md has the details).
GESTURES = {
    "draw": [["Index finger up", "Draw"], ["Fist held 0.7 s", "Undo"], ["Open palm held 0.7 s", "Redo"]],
    "keyboard": [["Index finger over a key", "Choose the key"], ["Pinch", "Press the key"],
                 ["Fist held 1.5 s", "Leave keyboard mode"]],
    "mouse": [["Index finger", "Move the cursor"], ["Pinch and let go", "Click"],
              ["Pinch and hold", "Drag"], ["Index and middle finger up, move up or down", "Scroll"],
              ["Fist held 2 s", "Emergency stop"]],
    "volume": [["Thumb and index apart or together", "Volume up or down"], ["Pinky up", "Lock the volume"],
               ["Index, middle and ring finger up, held 0.8 s", "Mute or unmute"],
               ["Fist held 2 s", "Emergency stop"]],
    "zoom": [["Thumb and index apart or together", "Zoom in or out"], ["Pinky up", "Lock the zoom"],
             ["Fist held 2 s", "Emergency stop"]],
    "media": [["Open hand held", "Play or pause"], ["Index finger up held", "Next track"],
              ["Index and middle finger up held", "Previous track"], ["Fist held 2 s", "Emergency stop"]],
}
MAX_HANDS = 1                # how many hands the engine tracks (hand_tracking.HandTracker uses one)


class ServiceError(Exception):
    """Something the caller asked for cannot be done now. code is stable and meant for programs."""
    code = "conflict"

    def __init__(self, text, code=None):
        super().__init__(text)
        self.text = text
        if code:
            self.code = code


class NotRunning(ServiceError):
    code = "engine_not_running"


class UnknownMode(ServiceError):
    code = "unknown_mode"


class SystemControlDisabled(ServiceError):
    code = "system_control_disabled"


class SystemControlNotAuthorized(ServiceError):
    code = "system_control_not_authorized"


class ShuttingDown(ServiceError):
    code = "shutting_down"


@dataclasses.dataclass(frozen=True)
class Settings:
    camera_index: int = 0
    preview_quality: int = 75
    preview_width: int = 1280
    preview_fps: int = 30


def _default_engine(width, height, system):
    return Engine(width, height, system=system)


class TrackingService:
    def __init__(self, engine_factory=None, system=None, idle_grace=10.0):
        """engine_factory(width, height, system) builds the engine once the first picture arrives.
        system is the object that may change the computer (None = this agent may not).
        idle_grace: seconds without any WebSocket before tracking stops by itself (None = never)."""
        self.events = EventHub()
        self.preview = EventHub()
        self._engine_factory = engine_factory or _default_engine
        self._system = system
        self._idle_grace = idle_grace

        self._lock = threading.RLock()          # state, settings, bookkeeping
        self._engine_lock = threading.Lock()    # the engine is used by one thread at a time
        self._device = threading.Lock()         # held while the webcam is open
        self._state = "stopped"
        self._error = None
        self._thread = None
        self._stop = None
        self._engine = None
        self._settings = Settings()
        self._mode_settings = mode_settings.all_defaults()     # kept while tracking is stopped
        self._capabilities = None
        self._mode = DEFAULT_MODE
        self._armed = False
        self._frame_size = None
        self._fps = 0.0
        self._hand_present = False
        self._started_at = None
        self._clients = 0
        self._idle_timer = None
        self._shutdown = False

    # --- what the page can read ----------------------------------------------------------------
    @property
    def system_control_available(self):
        return self._system is not None

    @property
    def clients(self):
        return self._clients

    def status(self):
        with self._lock:
            return {
                "state": self._state,
                "mode": self._mode,
                "armed": self._armed,
                "max_hands": MAX_HANDS,
                "camera_index": self._settings.camera_index,
                "frame": ({"width": self._frame_size[0], "height": self._frame_size[1]}
                          if self._frame_size else None),
                "fps": round(self._fps, 1),
                "hand_present": self._hand_present,
                "started_at": self._started_at,
                "error": self._error,
            }

    def settings(self):
        with self._lock:
            return dataclasses.asdict(self._settings)

    def _system_capabilities(self):
        """{mode: (works, reason)} for the modes that act on the computer; asked once."""
        if self._capabilities is None:
            ask = getattr(self._system, "capabilities", None)
            self._capabilities = ask() if callable(ask) else {}
        return self._capabilities

    def modes(self):
        from engine import MODE_INFO, MODE_NOTES
        with self._lock:
            active = self._mode
            engine = self._engine if self._state == "running" else None
        items = []
        for mode in MODES:
            system_mode = mode in SYSTEM_MODES
            works, why = self._system_capabilities().get(mode, (True, "")) if system_mode else (True, "")
            if system_mode and not self.system_control_available:
                works, why = False, "The agent was started without --allow-system-control."
            item = {
                "id": mode,
                "name": MODE_INFO[mode][0],
                "description": MODE_INFO[mode][1],
                "notes": MODE_NOTES.get(mode, ""),
                "requires_system_control": system_mode,
                "available": works,
                "unavailable_reason": "" if works else why,
                "active": mode == active,
                "gestures": GESTURES[mode],
                "has_settings": bool(mode_settings.MODE_SETTINGS[mode]),
            }
            if mode == "keyboard" and engine is not None:
                item["layout"] = engine.controls["keyboard"].layout()
            items.append(item)
        return {"active": active, "modes": items}

    def mode_settings(self):
        """Every mode's settings: the fields the page can show, and what they are set to now."""
        with self._lock:
            values = {mode: dict(v) for mode, v in self._mode_settings.items()}
        return {mode: {"fields": mode_settings.describe(mode), "values": values[mode]}
                for mode in MODES if mode_settings.MODE_SETTINGS[mode]}

    def update_mode_settings(self, mode, changes):
        """Change the settings of one mode (the values were checked by the web layer, and are checked
        again). Takes effect at once if tracking runs. Returns that mode's settings."""
        if mode not in MODES:
            raise UnknownMode(f"unknown mode: {mode!r}")
        try:
            clean = mode_settings.validate(mode, changes)
        except ValueError as exc:
            raise ServiceError(str(exc), "invalid_request") from exc
        with self._lock:
            engine = self._engine if self._state == "running" else None
        if engine is not None:
            with self._engine_lock:
                if self._engine is engine:
                    engine.configure(mode, clean)
        with self._lock:
            self._mode_settings[mode].update(clean)
            return dict(self._mode_settings[mode])

    # --- start and stop --------------------------------------------------------------------------
    def start(self):
        """Switch the camera on. Returns True if this call started it, False if it was already
        starting or running. The result of opening the camera arrives later, as engine_status."""
        with self._lock:
            if self._shutdown:
                raise ShuttingDown("the agent is shutting down")
            if self._state in ("starting", "running"):
                return False
            if self._state == "stopping":
                raise ServiceError("Tracking is still stopping. Try again in a moment.", "engine_stopping")
            self._state, self._error = "starting", None
            self._mode, self._armed = DEFAULT_MODE, False
            self._frame_size, self._fps, self._hand_present, self._started_at = None, 0.0, False, None
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(self._stop, self._settings.camera_index),
                                            name="gestureos-tracking", daemon=True)
            self._publish_status()
            self._thread.start()
            self._schedule_idle_stop()
            return True

    def stop(self):
        """Switch the camera off and give it back. Returns False if it was already stopped."""
        with self._lock:
            if self._state in ("stopped", "stopping"):
                return False
            thread, stop = self._thread, self._stop
            previous_mode = self._mode
            self._state = "stopping"
            self._cancel_idle_timer()
        stop.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=STOP_WAIT_SECONDS)
            if thread.is_alive():       # a later start() waits for the camera, see DEVICE_WAIT_SECONDS
                logger.warning("the camera thread did not stop within %s seconds", STOP_WAIT_SECONDS)
        with self._lock:
            self._state, self._error = "stopped", None
            self._engine = None
            self._mode, self._armed = DEFAULT_MODE, False
            self._frame_size, self._fps, self._hand_present, self._started_at = None, 0.0, False, None
            if previous_mode != DEFAULT_MODE:
                self._publish("mode_changed", {"mode": DEFAULT_MODE, "previous": previous_mode, "armed": False})
            self._publish_status()
        self.preview.publish(events=["end"])
        return True

    def shutdown(self):
        with self._lock:
            self._shutdown = True
            self._cancel_idle_timer()
        self.stop()

    # --- modes --------------------------------------------------------------------------------------
    def activate_mode(self, mode, allow_system=False):
        """Make mode the active one. Returns False if it already was. Modes that control the
        computer need allow_system=True, which the web layer only passes for an authorized session."""
        if mode not in MODES:
            raise UnknownMode(f"unknown mode: {mode!r}")
        system_mode = mode in SYSTEM_MODES
        if system_mode and self._system is None:
            raise SystemControlDisabled("This agent was started without system control. "
                                        "Start it with --allow-system-control to use this mode.")
        if system_mode:
            works, why = self._system_capabilities().get(mode, (True, ""))
            if not works:
                raise ServiceError(f"The {mode} mode does not work on this computer. {why}".strip(), "mode_unavailable")
        if system_mode and not allow_system:
            raise SystemControlNotAuthorized("This mode controls the computer and needs a session "
                                             "that was paired with system control.")
        with self._lock:
            engine = self._engine if self._state == "running" else None
        if engine is None:
            raise NotRunning("Start tracking first.")
        with self._engine_lock:
            if self._engine is not engine:      # it stopped while we waited
                raise NotRunning("Start tracking first.")
            previous = engine.mode
            if previous == mode:
                return False
            try:
                engine.set_mode(mode)
                engine.set_armed(system_mode)
            except Exception as exc:        # for example: no audio device for the volume mode
                logger.exception("could not activate mode %s", mode)
                try:
                    engine.set_armed(False)
                    engine.set_mode(previous)
                except Exception:
                    logger.exception("could not return to mode %s", previous)
                raise ServiceError(f"The {mode} mode could not start: {exc}", "mode_unavailable") from exc
        with self._lock:
            self._mode, self._armed = mode, system_mode
            self._publish("mode_changed", {"mode": mode, "previous": previous, "armed": system_mode})
        return True

    def deactivate_mode(self, mode):
        """Leave a mode: the default mode (draw) becomes active again."""
        if mode not in MODES:
            raise UnknownMode(f"unknown mode: {mode!r}")
        with self._lock:
            if self._state != "running":
                raise NotRunning("Start tracking first.")
            if mode == DEFAULT_MODE:
                raise ServiceError("Draw is the default mode and cannot be deactivated. "
                                   "Activate another mode instead.", "default_mode")
            if self._mode != mode:
                raise ServiceError(f"Mode {mode!r} is not active.", "mode_not_active")
        return self.activate_mode(DEFAULT_MODE)

    def revoke_system_control(self):
        """Called when no session is allowed to control the computer any more."""
        with self._lock:
            leaving = self._armed
        if leaving:
            try:
                self.activate_mode(DEFAULT_MODE)
            except NotRunning:
                pass

    # --- settings -------------------------------------------------------------------------------------
    def update_settings(self, changes):
        """changes holds already checked values (see protocol.SettingsUpdate)."""
        with self._lock:
            if ("camera_index" in changes and changes["camera_index"] != self._settings.camera_index
                    and self._state not in ("stopped", "error")):
                raise ServiceError("The camera can only be changed while tracking is stopped.", "engine_running")
            self._settings = dataclasses.replace(self._settings, **changes)
            return dataclasses.asdict(self._settings)

    # --- who is watching -----------------------------------------------------------------------------
    def client_connected(self):
        with self._lock:
            self._clients += 1
            self._cancel_idle_timer()

    def client_disconnected(self):
        with self._lock:
            self._clients = max(0, self._clients - 1)
            if self._clients == 0:
                self._schedule_idle_stop()

    def _schedule_idle_stop(self):
        """With nobody watching, the camera must not stay on forever."""
        self._cancel_idle_timer()
        if self._idle_grace is None or self._clients > 0 or self._state not in ("starting", "running"):
            return
        self._idle_timer = threading.Timer(self._idle_grace, self._idle_expired)
        self._idle_timer.daemon = True
        self._idle_timer.start()

    def _cancel_idle_timer(self):
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def _idle_expired(self):
        with self._lock:
            if self._clients > 0:
                return
        logger.info("nobody is connected: stopping the camera")
        self.stop()

    # --- publishing ----------------------------------------------------------------------------------
    def _publish(self, kind, data):
        self.events.publish([encode(message(kind, data))])

    def _publish_status(self):
        self._publish("engine_status", self.status())

    def _left_mode_by_fist(self, reason):
        """The engine saw a fist held (the emergency stop in the computer modes, the exit in keyboard
        mode) and has already gone back to draw mode with the controls off. Bring the service's own
        record in line and tell every page, with the reason."""
        with self._lock:
            previous = self._mode
            self._mode, self._armed = DEFAULT_MODE, False
            self._publish("mode_changed", {"mode": DEFAULT_MODE, "previous": previous, "armed": False,
                                           "reason": reason})

    # --- the camera thread ----------------------------------------------------------------------------
    def _run(self, stop, camera_index):
        translator = FrameTranslator()
        camera = engine = None
        failure = None
        got_device = self._device.acquire(timeout=DEVICE_WAIT_SECONDS)
        try:
            if not got_device:
                failure = ("camera_busy", "The camera is still shutting down. Please try again.")
                return
            camera = Camera(camera_index, WIDTH, HEIGHT)
            try:
                camera.open()
            except CameraError as exc:
                failure = ("camera_unavailable", str(exc))
                return

            counted, window_start, last_preview = 0, time.monotonic(), 0.0
            while not stop.is_set():
                frame = cv2.flip(camera.read(), 1)
                height, width = frame.shape[:2]
                if engine is None:
                    engine = self._engine_factory(width, height, self._system)
                    with self._lock:
                        engine.apply_settings(self._mode_settings)
                    if not self._mark_running(stop, engine, (width, height)):
                        return
                with self._engine_lock:
                    result = engine.process(frame, time.monotonic())

                for reason in ("emergency_stop", "exit_mode"):
                    if reason in result["events"]:
                        result["events"] = [e for e in result["events"] if e != reason]
                        self._left_mode_by_fist(reason)
                events, hands = translator.translate(result, (width, height))
                self.events.publish([encode(m) for m in events], encode(hands) if hands else None)
                self._hand_present = bool(result["hands"])

                now = time.monotonic()
                counted += 1
                if now - window_start >= 1.0:
                    self._fps = counted / (now - window_start)
                    counted, window_start = 0, now
                settings = self._settings
                if self.preview.count and now - last_preview >= 1.0 / settings.preview_fps:
                    last_preview = now
                    jpeg = self._encode_preview(frame, settings)
                    if jpeg is not None:
                        self.preview.publish(latest=jpeg)
        except CameraError as exc:
            failure = ("camera_lost", str(exc))
        except Exception as exc:        # never die silently: the page would wait forever
            logger.exception("tracking failed")
            failure = ("engine_failed", f"The tracking engine failed: {exc}")
        finally:
            with self._lock:
                if self._engine is engine:
                    self._engine = None
            if camera is not None:
                camera.release()
            if engine is not None:
                with self._engine_lock:
                    try:
                        engine.close()
                    except Exception:
                        logger.exception("closing the engine failed")
            if got_device:
                self._device.release()
            self._finished(stop, failure, translator.close())

    @staticmethod
    def _encode_preview(frame, settings):
        if frame.shape[1] > settings.preview_width:
            scale = settings.preview_width / frame.shape[1]
            frame = cv2.resize(frame, (settings.preview_width, round(frame.shape[0] * scale)),
                               interpolation=cv2.INTER_AREA)
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, settings.preview_quality])
        return jpeg.tobytes() if ok else None

    def _mark_running(self, stop, engine, size):
        with self._lock:
            if self._stop is not stop or stop.is_set():
                return False        # the engine is closed by the caller's cleanup
            self._engine, self._frame_size = engine, size
            self._state, self._started_at = "running", now_ms()
            self._publish_status()
            return True

    def _finished(self, stop, failure, closing):
        """The camera thread has ended and the camera is free again."""
        if closing:
            self.events.publish([encode(m) for m in closing])
        with self._lock:
            if self._stop is not stop or stop.is_set():
                return          # stop() (or a newer start) looks after the state
            self._engine = None
            previous_mode = self._mode
            self._mode, self._armed, self._hand_present = DEFAULT_MODE, False, False
            self._frame_size, self._fps = None, 0.0
            if failure:
                code, text = failure
                self._state = "error"
                self._error = {"code": code, "message": text, "at": now_ms()}
                self._cancel_idle_timer()
                if previous_mode != DEFAULT_MODE:
                    self._publish("mode_changed", {"mode": DEFAULT_MODE, "previous": previous_mode, "armed": False})
                self.events.publish([encode(error_message(code, text, recoverable=True))])
            else:
                self._state = "stopped"
            self._publish_status()
        self.preview.publish(events=["end"])
