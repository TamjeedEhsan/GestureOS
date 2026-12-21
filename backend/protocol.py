"""The messages GestureOS sends and accepts. Plain data only: no threads, no web framework, no camera.

Every message the agent sends over the WebSocket looks like this:

    {"type": "hand_detected", "timestamp": 1790000000123, "data": {...}}

timestamp is in milliseconds since 1970. The full list of types is in docs/API.md.
"""
import json
import time
from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError

API_VERSION = 1
MAX_CLIENT_MESSAGE_BYTES = 4096

# What the page can change with PATCH /settings, and the values it may use.
SETTING_LIMITS = {
    "camera_index": (0, 9),
    "preview_quality": (30, 95),      # JPEG quality of the preview picture
    "preview_width": (320, 1280),     # the preview is scaled down to at most this many pixels wide
    "preview_fps": (1, 30),           # the preview never goes faster than this
}


class SettingsUpdate(BaseModel):
    """The body of PATCH /settings: any of these, and nothing else."""
    model_config = ConfigDict(extra="forbid")

    camera_index: Optional[int] = Field(None, ge=SETTING_LIMITS["camera_index"][0], le=SETTING_LIMITS["camera_index"][1])
    preview_quality: Optional[int] = Field(None, ge=SETTING_LIMITS["preview_quality"][0], le=SETTING_LIMITS["preview_quality"][1])
    preview_width: Optional[int] = Field(None, ge=SETTING_LIMITS["preview_width"][0], le=SETTING_LIMITS["preview_width"][1])
    preview_fps: Optional[int] = Field(None, ge=SETTING_LIMITS["preview_fps"][0], le=SETTING_LIMITS["preview_fps"][1])

    def changes(self):
        return self.model_dump(exclude_none=True)


# --- building and encoding messages --------------------------------------------------------
def now_ms():
    return int(time.time() * 1000)


def message(kind, data=None, timestamp=None):
    return {"type": kind, "timestamp": now_ms() if timestamp is None else timestamp, "data": data or {}}


def error_message(code, text, recoverable=True):
    return message("error", {"code": code, "message": text, "recoverable": recoverable})


def _plain(value):
    """json.dumps cannot write numpy numbers; turn them into normal ones."""
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(f"cannot send {type(value).__name__}")


def encode(msg):
    return json.dumps(msg, separators=(",", ":"), default=_plain)


# --- messages from the page ----------------------------------------------------------------
class ProtocolError(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code, self.text = code, text


class ClientMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["auth", "ping"]
    id: Union[str, int, None] = None
    data: dict[str, Any] = Field(default_factory=dict)


class AuthData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=256)


def parse_client_message(text):
    """Check one text message from the page. Raises ProtocolError with a code the page can read."""
    if len(text.encode("utf-8", "replace")) > MAX_CLIENT_MESSAGE_BYTES:
        raise ProtocolError("message_too_large", f"messages can be at most {MAX_CLIENT_MESSAGE_BYTES} bytes")
    try:
        raw = json.loads(text)
    except ValueError:
        raise ProtocolError("invalid_json", "the message is not valid JSON") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("type"), str):
        raise ProtocolError("invalid_message", 'a message is a JSON object with a string "type"')
    if raw["type"] not in ("auth", "ping"):
        raise ProtocolError("unsupported_message", f"unsupported message type: {raw['type'][:40]!r}")
    try:
        parsed = ClientMessage.model_validate(raw)
        if parsed.type == "auth":
            AuthData.model_validate(parsed.data)
    except ValidationError:
        raise ProtocolError("invalid_message", f'invalid "{raw["type"]}" message') from None
    return parsed


# --- engine results -> messages ----------------------------------------------------------------
class FrameTranslator:
    """Turns what the engine reports for each picture into messages for the page.

    It only notices changes (a hand appeared, the pen went down, ...). It does not decide what a
    gesture is: the engine does that. One translator belongs to one camera session.
    """
    DRAWING_COMMANDS = ("undo", "redo")

    def __init__(self):
        self._hands = set()         # ids of the hands seen in the last picture
        self._gesture = None        # gesture of the main hand (hand 0)
        self._pen = False
        self._pen_point = None
        self._mode = None
        self._error = None

    def translate(self, result, size, timestamp=None):
        """Returns (events, frame). events are messages that must all be delivered, in order.
        frame is the hand_landmarks message, or None when no hand is visible; if the page is slow
        it may skip frames, but never events."""
        mode, state = result["mode"], result["state"]
        hands = [[[round(x, 4), round(y, 4)] for x, y in hand] for hand in result["hands"]]
        ids = set(range(len(hands)))
        events = []

        def add(kind, data):
            events.append(message(kind, data, timestamp))

        if self._mode is not None and mode != self._mode:
            self._gesture = None
            self._release_pen(events, timestamp)
        self._mode = mode

        for hand_id in sorted(self._hands - ids):
            if hand_id == 0:
                self._release_pen(events, timestamp)
                self._gesture = None
            add("hand_lost", {"hand_id": hand_id})
        for hand_id in sorted(ids - self._hands):
            add("hand_detected", {"hand_id": hand_id})
        self._hands = ids

        if hands:
            gesture = state.get("pose", state.get("gesture"))
            if gesture != self._gesture:
                if gesture is not None:
                    add("gesture_recognized", {"hand_id": 0, "gesture": gesture, "previous": self._gesture})
                self._gesture = gesture

            if mode == "draw":
                tip = hands[0][8]
                pen = bool(state.get("pen"))
                if pen:
                    self._pen_point = tip
                if pen and not self._pen:
                    add("drawing_event", {"event": "pen_down", "point": tip})
                elif self._pen and not pen:
                    add("drawing_event", {"event": "pen_up", "point": tip})
                self._pen = pen

        for command in result["events"]:
            if command in self.DRAWING_COMMANDS:
                add("drawing_event", {"event": command})

        problem = state.get("error")
        if problem and problem != self._error:
            events.append(error_message("mode_error", str(problem)))
        self._error = problem

        frame = None
        if hands:
            frame = message("hand_landmarks", {
                "hands": [{"hand_id": i, "landmarks": points, "fingers": result["fingers"][i]}
                          for i, points in enumerate(hands)],
                "mode": mode,
                "state": state,
                "frame": {"width": size[0], "height": size[1]},
            }, timestamp)
        return events, frame

    def close(self, timestamp=None):
        """The camera session ended: say what stopped (a hand that was visible, a pen that was down)."""
        events = []
        self._release_pen(events, timestamp)
        for hand_id in sorted(self._hands):
            events.append(message("hand_lost", {"hand_id": hand_id}, timestamp))
        self._hands = set()
        self._gesture = None
        return events

    def _release_pen(self, events, timestamp):
        if self._pen:
            events.append(message("drawing_event", {"event": "pen_up", "point": self._pen_point}, timestamp))
            self._pen = False
