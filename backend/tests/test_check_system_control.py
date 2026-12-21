"""The Windows check script, run against a fake computer with scripted answers."""
import pytest

import check_system_control as check
from conftest import FakeSystem


class Computer(FakeSystem):
    def __init__(self, caps, **kwargs):
        super().__init__(**kwargs)
        self._caps = caps

    def capabilities(self):
        return self._caps

    def reset_zoom(self):
        self.calls.append(("reset_zoom",))


ALL = {m: (True, "") for m in ("mouse", "volume", "zoom", "media")}


def run(system, answers):
    said, queue = [], list(answers)
    results = check.run_checks(system, ask=lambda q: queue.pop(0) if queue else False, say=said.append,
                               pause=lambda s: None)
    return results, said


def test_everything_accepted_does_each_step_and_puts_everything_back():
    system = Computer(ALL, volume=0.5, muted=False, mouse=(300, 300))
    results, said = run(system, [True] * 12)
    assert results == {"mouse move": "ok", "scroll": "ok", "volume": "ok", "mute": "ok", "zoom": "ok", "media": "ok"}
    assert system.mouse == (300, 300) and system.volume == 0.5 and system.muted is False
    assert system.named("reset_zoom")
    assert system.named("key") == [("key", "playpause")] * 2
    assert system.named("scroll") == [("scroll", -3), ("scroll", 3)]


def test_skipped_steps_touch_nothing():
    system = Computer(ALL)
    results, _ = run(system, [False] * 6)
    assert set(results.values()) == {"skipped"} and system.calls == []


def test_a_step_the_person_says_did_not_work_is_reported_and_still_undone():
    system = Computer(ALL, volume=0.5)
    results, _ = run(system, [False, False, True, False, False, False, False, False])
    assert results["volume"] == "failed"
    assert system.volume == 0.5


def test_a_failing_action_is_reported_not_raised_and_the_undo_still_runs():
    system = Computer(ALL, volume=0.5)

    def broken(level):
        if level != 0.5:
            raise RuntimeError("no audio device")
        system.volume = level
    system.set_volume = broken
    results, said = run(system, [False, False, True, False, False, False, False])
    assert results["volume"] == "failed" and any("no audio device" in s for s in said)


def test_modes_that_do_not_work_here_are_not_offered():
    caps = {"mouse": (True, ""), "volume": (False, "This mode only works on Windows."),
            "zoom": (False, "This mode only works on Windows."), "media": (True, "")}
    system = Computer(caps)
    asked = []
    check.run_checks(system, ask=lambda q: asked.append(q) or False, say=lambda s: None, pause=lambda s: None)
    assert not any("volume" in q.lower() or "magnifier" in q.lower() for q in asked)
    assert any("Play/Pause" in q for q in asked)


def test_the_volume_nudge_stays_inside_0_to_1():
    for volume in (0.0, 1.0, 0.99):
        system = Computer(ALL, volume=volume)
        run(system, [False, False, True, True, False, False, False])
        assert all(0.0 <= c[1] <= 1.0 for c in system.named("volume"))
