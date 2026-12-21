"""What can be configured for each mode: one table that the controls, the API and the page all use.

Each field is (default, minimum, maximum, step, label, description, unit). The API checks every
change against this table, and the controls check again when they are given a value, so a number
that is out of range never reaches a control.
"""
import dataclasses
from typing import Optional

from pydantic import ConfigDict, Field, create_model


@dataclasses.dataclass(frozen=True)
class Field_:
    default: float
    minimum: float
    maximum: float
    step: float
    label: str
    description: str
    unit: str = ""

    @property
    def is_int(self):
        return float(self.step).is_integer() and float(self.default).is_integer()


MODE_SETTINGS = {
    "draw": {},
    "keyboard": {},
    "mouse": {
        "sensitivity": Field_(1.0, 0.5, 2.0, 0.1, "Sensitivity",
                              "Higher: a smaller part of the camera picture reaches the whole screen."),
        "smoothing": Field_(5, 2, 12, 1, "Smoothing", "Higher: a steadier but slower cursor."),
        "scroll_speed": Field_(5, 1, 10, 1, "Scroll speed", "How far the page moves when you move your hand."),
        "click_cooldown": Field_(0.4, 0.2, 1.5, 0.1, "Time between clicks",
                                 "Two clicks closer together than this are counted as one.", "s"),
        "drag_hold": Field_(0.5, 0.3, 1.0, 0.1, "Hold to drag",
                            "Keep the pinch closed this long to start dragging instead of clicking.", "s"),
    },
    "volume": {
        "speed": Field_(35, 10, 100, 5, "Speed", "The most the volume can change in one second.", "points/s"),
    },
    "zoom": {
        "max_zoom": Field_(5, 2, 5, 1, "Strongest zoom", "The most the screen can be magnified."),
    },
    "media": {
        "hold_seconds": Field_(0.7, 0.4, 1.5, 0.1, "Hold time",
                               "How long to hold a hand shape before it counts.", "s"),
    },
}


def defaults(mode):
    return {name: f.default for name, f in MODE_SETTINGS[mode].items()}


def all_defaults():
    return {mode: defaults(mode) for mode in MODE_SETTINGS}


def describe(mode):
    """The fields of a mode, for the page to build its controls from."""
    return [{"name": name, "label": f.label, "description": f.description, "unit": f.unit,
             "min": f.minimum, "max": f.maximum, "step": f.step, "default": f.default}
            for name, f in MODE_SETTINGS[mode].items()]


def validate(mode, values):
    """Returns the values as numbers of the right kind. Raises ValueError for anything unknown or out of range."""
    fields = MODE_SETTINGS[mode]
    if not isinstance(values, dict):
        raise ValueError("settings must be an object")
    clean = {}
    for name, value in values.items():
        field = fields.get(name)
        if field is None:
            raise ValueError(f"{mode} has no setting called {name!r}")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            raise ValueError(f"{name} must be a number")
        if not field.minimum <= value <= field.maximum:
            raise ValueError(f"{name} must be between {field.minimum:g} and {field.maximum:g}")
        clean[name] = int(round(value)) if field.is_int else float(value)
    return clean


def request_model(mode):
    """A pydantic model for the PATCH body of one mode (unknown fields are refused)."""
    annotations = {}
    for name, f in MODE_SETTINGS[mode].items():
        kind = int if f.is_int else float
        annotations[name] = (Optional[kind], Field(None, ge=f.minimum, le=f.maximum))
    return create_model(f"{mode.title()}SettingsUpdate", __config__=ConfigDict(extra="forbid"), **annotations)

