"""The original desktop app: a window with the webcam picture, using the same engine as the web agent.

Run it from this folder with:  python main.py      (it cannot run at the same time as server.py,
because only one program can use the webcam)

The engine decides what the hand is doing. This file only shows the window and keeps the drawing.
Keys: D draw, K keyboard, M mouse, V volume, Z zoom, P media, U undo, R redo, C clear,
S save, I instructions, Q quit.
"""
import os
import time
from datetime import datetime

import cv2
import numpy as np

import desktop_overlay as overlay
from camera import Camera, CameraError
from color_picker import ColorPicker
from engine import Engine
from instructions import InstructionsPanel
from system_control import SystemControl

WINDOW = "Gesture Controller"
MODE_KEYS = {"d": "draw", "k": "keyboard", "m": "mouse", "v": "volume", "z": "zoom", "p": "media"}

camera = Camera(0, 1920, 1080, fps=30)
camera.open()
frame = cv2.flip(camera.read(), 1)
H, W = frame.shape[:2]
print(f"Camera Resolution: {W}x{H}")

engine = Engine(W, H, system=SystemControl())
engine.set_armed(True)          # this program is started on purpose, so the controls may act
picker = ColorPicker(W)
instructions = InstructionsPanel(W, H)

cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
cv2.resizeWindow(WINDOW, 1280, 800)
cv2.setMouseCallback(WINDOW, instructions.on_mouse)

canvas = np.zeros((H, W, 3), dtype=np.uint8)
prev = None

# Undo / Redo history
strokes = []
redo_stack = []
current_stroke = None


def finish_stroke():
    global current_stroke

    if current_stroke:
        strokes.append(current_stroke)
        redo_stack.clear()
        current_stroke = None


def rebuild_canvas():
    global canvas

    canvas = np.zeros((H, W, 3), dtype=np.uint8)

    for stroke in strokes:
        for start, end, color, thickness in stroke:
            cv2.line(canvas, start, end, color, thickness)


def undo():
    if strokes:
        redo_stack.append(strokes.pop())
        rebuild_canvas()


def redo():
    if redo_stack:
        strokes.append(redo_stack.pop())
        rebuild_canvas()


def draw_mode(frame, result):
    """The drawing: index finger draws, two fingers pick a color, a held fist or open palm undoes or redoes."""
    global prev, current_stroke

    for command in result["events"]:
        finish_stroke()
        undo() if command == "undo" else redo()
        prev = None

    pose, hand = result["state"]["pose"], engine.hand
    if pose == "lift":
        prev = None
        x, y = hand.tip
        picker.select(x, y)
        cv2.circle(frame, (x, y), 12, (255, 255, 255), 2)
    elif pose == "pen":
        x, y = hand.tip
        if y > picker.height:
            if prev is None:
                prev = (x, y)
            if current_stroke is None:
                current_stroke = []
            cv2.line(canvas, prev, (x, y), picker.color, picker.thickness)
            current_stroke.append((prev, (x, y), picker.color, picker.thickness))
            prev = (x, y)
            cv2.circle(frame, (x, y), 10, (255, 255, 255), 2)
        else:
            finish_stroke()
            prev = None
    else:                       # fist, open palm, no hand, or any other shape
        finish_stroke()
        prev = None

    mask = cv2.cvtColor(canvas, cv2.COLOR_BGR2GRAY) > 0
    frame[mask] = canvas[mask]
    picker.draw(frame)


def show_mode(frame, result):
    """Draw the active mode's on-screen display."""
    hand, state, mode = engine.hand, result["state"], result["mode"]

    if mode == "draw":
        draw_mode(frame, result)
    elif mode == "keyboard":
        if hand:
            cv2.circle(frame, hand.tip, 8, (255, 255, 255), cv2.FILLED)
        overlay.draw_keyboard(frame, engine.controls["keyboard"])
    elif mode == "mouse":
        overlay.draw_mouse_box(frame, engine.controls["mouse"])
        if hand:
            cv2.circle(frame, hand.tip, 8, (255, 0, 255), cv2.FILLED)
    elif mode == "volume":
        if hand:
            overlay.draw_pinch_line(frame, hand, state["locked"])
        overlay.draw_volume(frame, state["level"])
    elif mode == "zoom":
        if hand:
            overlay.draw_pinch_line(frame, hand, state["locked"])
        overlay.draw_zoom(frame, state["level"])
    elif mode == "media":
        overlay.draw_media(frame, state)


def save_drawing():
    mask = cv2.cvtColor(canvas, cv2.COLOR_BGR2GRAY) > 0
    if not mask.any():
        return "Nothing to save"
    out = cv2.cvtColor(canvas, cv2.COLOR_BGR2BGRA)
    out[:, :, 3] = mask.astype(np.uint8) * 255
    name = datetime.now().strftime("drawings/drawing_%Y%m%d_%H%M%S.png")
    cv2.imwrite(name, out)
    return f"Saved {name}"


save_msg = ""
save_time = 0
os.makedirs("drawings", exist_ok=True)

try:
    while True:
        try:
            frame = cv2.flip(camera.read(), 1)
        except CameraError:
            break

        result = engine.process(frame, time.monotonic(), draw=True)
        show_mode(frame, result)

        cv2.putText(frame, f"Mode: {result['mode']}", (10, frame.shape[0] - 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
        if time.time() - save_time < 2:
            cv2.putText(frame, save_msg, (10, frame.shape[0] - 45),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        instructions.draw(frame)
        cv2.imshow(WINDOW, frame)
        key = cv2.waitKey(1) & 0xFF

        if key == ord('q'):
            break
        elif key == ord('u'):
            finish_stroke()
            undo()
            prev = None
        elif key == ord('r'):
            finish_stroke()
            redo()
            prev = None
        elif key == ord('c'):
            canvas = np.zeros((H, W, 3), dtype=np.uint8)
            strokes.clear()
            redo_stack.clear()
            current_stroke = None
            prev = None
        elif key != 255 and chr(key) in MODE_KEYS:
            finish_stroke()
            engine.set_mode(MODE_KEYS[chr(key)])
            prev = None
        elif key == ord('i'):
            instructions.toggle()
        elif key == ord('s'):
            save_msg, save_time = save_drawing(), time.time()
finally:
    camera.release()
    engine.close()              # also puts the screen zoom back to normal
    cv2.destroyAllWindows()
