"""Runs the whole desktop app (main.py) with a fake webcam, window and computer.

It cannot show the window, but it proves that main.py still works on top of the engine:
drawing, saving, every mode, and shutting down cleanly.
"""
import runpy
import time
from pathlib import Path

import cv2

import system_control
import volume_control
import zoom_control

MAIN = Path(__file__).resolve().parent.parent / "main.py"
NO_KEY = 255
PEN = [0, 1, 0, 0, 0]
PALM = [0, 1, 1, 1, 1]      # thumb ignored: index, middle, ring and pinky up
OTHER = [0, 0, 1, 0, 0]     # only the middle finger: not a pen, and not a media command


def test_desktop_app_runs_every_mode_and_shuts_down_cleanly(world, system, monkeypatch, tmp_path):
    # (what the fingers do during the frame, the key pressed at the end of the frame)
    plan = [(PEN, NO_KEY)] * 3 + [(PEN, ord("s"))]
    # Every mode that acts on the computer ignores the hand for 1.5 s after it starts (8 pictures here),
    # and media also needs to see a hand shape that is not a command before it counts one.
    plan += [(PEN, ord("v"))] + [(PEN, NO_KEY)] * 12
    plan += [(PEN, ord("z"))] + [(PEN, NO_KEY)] * 12
    plan += [(OTHER, ord("p"))] + [(OTHER, NO_KEY)] * 9 + [(PALM, NO_KEY)] * 6
    plan += [(PEN, ord("m"))] + [(PEN, NO_KEY)] * 12
    plan += [(PEN, ord("k"))] + [(PEN, NO_KEY)] * 2
    plan += [(PEN, ord("d")), (PEN, ord("u")), (PEN, ord("r")), (PEN, ord("c")), (PEN, ord("q"))]

    step = {"i": 0}
    world["fingers"] = plan[0][0]

    def wait_key(delay):
        key = plan[step["i"]][1]
        step["i"] += 1
        if step["i"] < len(plan):
            world["fingers"] = plan[step["i"]][0]
        return key

    clock = {"t": 0.0}

    def fake_clock():
        clock["t"] += 0.2                                  # every frame is 0.2 s later
        return clock["t"]

    shown = []
    for name in ("namedWindow", "resizeWindow", "setMouseCallback", "destroyAllWindows"):
        monkeypatch.setattr(cv2, name, lambda *a, **k: None)
    monkeypatch.setattr(cv2, "imshow", lambda name, frame: shown.append(frame.shape))
    monkeypatch.setattr(cv2, "waitKey", wait_key)
    monkeypatch.setattr(time, "monotonic", fake_clock)
    monkeypatch.setattr(system_control, "SystemControl", lambda: system)
    monkeypatch.chdir(tmp_path)
    # The fake hand never moves, so it cannot "pick up" the volume or the zoom the way a real hand does
    # (that is tested in test_controls.py). Here the pick-up is made easy so the wiring can be checked.
    monkeypatch.setattr(volume_control, "PICKUP", 5.0)
    monkeypatch.setattr(zoom_control.ZoomController, "PICKUP", 50.0)

    runpy.run_path(str(MAIN), run_name="__main__")

    assert step["i"] == len(plan)                          # it ran until Q
    assert len(list((tmp_path / "drawings").glob("drawing_*.png"))) == 1     # S saved the drawing
    assert system.named("volume")                          # volume mode set the volume
    assert ("zoom", 2) in system.calls                     # zoom mode zoomed the screen
    assert system.named("key") == [("key", "playpause")]   # media mode: one play/pause
    assert system.named("move")                            # mouse mode moved the mouse
    assert system.calls[-1] == ("reset_zoom",)             # leaving gave the screen back
    assert world["open_now"] == 0 and world["tracker_closed"]
