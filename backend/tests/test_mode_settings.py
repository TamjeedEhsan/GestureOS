"""The table of mode settings: what can be set, and that nothing outside it gets through."""
import pytest
from pydantic import ValidationError

import mode_settings
from engine import MODES


def test_every_mode_is_in_the_table_and_the_defaults_are_inside_the_limits():
    assert set(mode_settings.MODE_SETTINGS) == set(MODES)
    for mode, fields in mode_settings.MODE_SETTINGS.items():
        for name, f in fields.items():
            assert f.minimum <= f.default <= f.maximum, (mode, name)
            assert f.label and f.description
    assert mode_settings.defaults("mouse")["sensitivity"] == 1.0
    assert mode_settings.defaults("draw") == {}


def test_describe_gives_the_page_what_it_needs_for_a_slider():
    fields = {f["name"]: f for f in mode_settings.describe("mouse")}
    assert set(fields["sensitivity"]) == {"name", "label", "description", "unit", "min", "max", "step", "default"}
    assert (fields["sensitivity"]["min"], fields["sensitivity"]["max"]) == (0.5, 2.0)
    assert mode_settings.describe("draw") == []


def test_validate_accepts_numbers_inside_the_limits_and_gives_the_right_kind():
    assert mode_settings.validate("mouse", {"smoothing": 6.4, "sensitivity": 2}) == {"smoothing": 6, "sensitivity": 2.0}
    assert isinstance(mode_settings.validate("mouse", {"smoothing": 6})["smoothing"], int)
    assert mode_settings.validate("volume", {"speed": 35}) == {"speed": 35}
    assert mode_settings.validate("mouse", {}) == {}


@pytest.mark.parametrize("mode,values", [
    ("mouse", {"sensitivity": 2.1}), ("mouse", {"sensitivity": 0.4}), ("mouse", {"smoothing": 13}),
    ("mouse", {"unknown": 1}), ("mouse", {"smoothing": "5"}), ("mouse", {"smoothing": True}),
    ("mouse", {"smoothing": None}), ("mouse", {"smoothing": float("nan")}), ("mouse", {"smoothing": float("inf")}),
    ("volume", {"speed": 101}), ("volume", {"speed": 9}), ("zoom", {"max_zoom": 6}),
    ("media", {"hold_seconds": 0.3}), ("draw", {"anything": 1}), ("keyboard", {"x": 1}),
    ("mouse", [1, 2]), ("mouse", "text"),
])
def test_validate_refuses_everything_else(mode, values):
    with pytest.raises(ValueError):
        mode_settings.validate(mode, values)


def test_the_request_model_checks_ranges_and_refuses_unknown_fields():
    Mouse = mode_settings.request_model("mouse")
    assert Mouse(sensitivity=1.5).model_dump(exclude_none=True) == {"sensitivity": 1.5}
    assert Mouse().model_dump(exclude_none=True) == {}
    for bad in ({"sensitivity": 9}, {"nope": 1}, {"smoothing": "x"}):
        with pytest.raises(ValidationError):
            Mouse(**bad)
    with pytest.raises(ValidationError):
        mode_settings.request_model("draw")(anything=1)
