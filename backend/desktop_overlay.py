"""Drawing the controls onto a frame, for the desktop window (main.py) only.

The web page draws its own versions of these, so none of this is used by the API.
"""
import cv2
import numpy as np

FONT = cv2.FONT_HERSHEY_SIMPLEX


def draw_mouse_box(frame, mouse):
    m = int(mouse.margin)
    cv2.rectangle(frame, (m, m), (mouse.frame_w - m, mouse.frame_h - m), (255, 0, 255), 2)


def draw_volume(frame, level):
    h = frame.shape[0]
    top, bottom, x = 100, h - 80, 40
    fill = int(np.interp(level, (0, 1), (bottom, top)))
    cv2.rectangle(frame, (x, top), (x + 30, bottom), (255, 255, 255), 2)
    cv2.rectangle(frame, (x, fill), (x + 30, bottom), (0, 255, 0), cv2.FILLED)
    cv2.putText(frame, f"{int(level * 100)}%", (x - 10, bottom + 30), FONT, 0.7, (255, 255, 255), 2)


def draw_pinch_line(frame, hand, locked):
    """The line between thumb and index fingertip (red when locked)."""
    p1 = (hand.landmarks[4][1], hand.landmarks[4][2])
    p2 = (hand.landmarks[8][1], hand.landmarks[8][2])
    color = (0, 0, 255) if locked else (0, 255, 0)
    cv2.line(frame, p1, p2, color, 3)
    cv2.circle(frame, p1, 8, color, cv2.FILLED)
    cv2.circle(frame, p2, 8, color, cv2.FILLED)


def draw_zoom(frame, level):
    cv2.putText(frame, f"Zoom: {level:.1f}x", (10, 40), FONT, 1, (0, 255, 0), 2)


def draw_media(frame, state):
    for i, text in enumerate(["Open palm: Play/Pause", "Index only: Next", "Peace sign: Previous"]):
        cv2.putText(frame, text, (10, 30 + i * 28), FONT, 0.6, (255, 255, 255), 2)

    if state["progress"] > 0:
        w = int(200 * state["progress"])
        cv2.rectangle(frame, (10, 125), (210, 145), (255, 255, 255), 2)
        cv2.rectangle(frame, (10, 125), (10 + w, 145), (0, 255, 0), cv2.FILLED)

    if state["message"]:
        cv2.putText(frame, state["message"], (10, 190), FONT, 1, (0, 255, 255), 3)


def draw_keyboard(frame, keyboard):
    overlay = frame.copy()
    for label, x1, y1, x2, y2 in keyboard.keys:
        color = (90, 90, 90)
        if label == keyboard.hover:
            color = (0, 255, 0) if keyboard.flash > 0 else (0, 200, 255)
        cv2.rectangle(overlay, (x1, y1), (x2, y2), color, cv2.FILLED)
    cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)  # semi-transparent keys

    for label, x1, y1, x2, y2 in keyboard.keys:
        cv2.rectangle(frame, (x1, y1), (x2, y2), (200, 200, 200), 1)
        cv2.putText(frame, label, (x1 + 8, y1 + 38), FONT, 0.6, (255, 255, 255), 2)

    cv2.rectangle(frame, (0, 0), (frame.shape[1], 50), (40, 40, 40), cv2.FILLED)
    cv2.putText(frame, keyboard.text[-30:] + "|", (10, 35), FONT, 0.9, (255, 255, 255), 2)
