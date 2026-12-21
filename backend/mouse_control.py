import numpy as np

import mode_settings

BASE_MARGIN = 100         # the edge of the picture that the fingertip cannot reach, at sensitivity 1
MAX_MARGIN_SHARE = 0.35   # ...but never more than this share of the picture
SCROLL_LINES_PER_FRAME_HEIGHT = 30   # lines scrolled when the hand crosses the whole picture, at speed 1


class MouseController:
    """Moves the real mouse with the index finger.

    Pinch thumb and index (and let go): click.
    Pinch and hold: drag. The button goes down after `drag_hold` seconds, follows the finger, and
    comes up when the pinch opens, the hand disappears, or the mode ends.
    Index and middle finger up (the "peace" sign), move the hand up or down: scroll. The cursor stays put.

    A click needs a fresh pinch (see activate) and two clicks closer than `click_cooldown` count as one.
    """

    def __init__(self, frame_w, frame_h, system, margin=BASE_MARGIN, smoothing=None):
        self.frame_w, self.frame_h = frame_w, frame_h
        self.system = system
        self.base_margin = margin
        defaults = mode_settings.defaults("mouse")
        self.sensitivity = defaults["sensitivity"]
        self.smoothing = defaults["smoothing"] if smoothing is None else smoothing   # higher = slower, steadier cursor
        self.scroll_speed = defaults["scroll_speed"]
        self.click_cooldown = defaults["click_cooldown"]
        self.drag_hold = defaults["drag_hold"]
        self.screen_w = self.screen_h = 0
        self.prev_x = self.prev_y = 0
        self._reset()

    def configure(self, **values):
        for name, value in mode_settings.validate("mouse", values).items():
            setattr(self, name, value)

    @property
    def margin(self):
        return min(self.base_margin * self.sensitivity, MAX_MARGIN_SHARE * min(self.frame_w, self.frame_h))

    def _reset(self):
        self.was_pinching = False
        self.can_click = False        # a pinch that is already closed when the mode starts is not a click:
                                      # the hand has to open (be seen not pinching) first
        self.pending_click = False    # a pinch is closed and has not become a drag yet
        self.pinch_start = 0.0
        self.dragging = False
        self.last_click = float("-inf")
        self.scroll_y = None          # where the hand was one picture ago, while scrolling
        self.scroll_rest = 0.0        # part of a line that has not been scrolled yet
        self.last_action = ""

    def activate(self):
        self.screen_w, self.screen_h = self.system.screen_size()
        self.prev_x, self.prev_y = self.system.mouse_position()
        self._reset()

    def deactivate(self):
        self._release()

    def _release(self):
        """Let go of the mouse button if it is held. Called whenever the hand cannot be trusted."""
        was_dragging, self.dragging = self.dragging, False
        self.pending_click = False
        self.scroll_y, self.scroll_rest = None, 0.0
        if was_dragging:
            self.system.mouse_up()

    @staticmethod
    def _scroll_pose(hand):
        index, middle, ring, pinky = hand.fingers[1:5]
        return index == 1 and middle == 1 and ring == 0 and pinky == 0

    def _follow(self, hand):
        m = self.margin
        x, y = hand.tip
        sx = np.interp(x, (m, self.frame_w - m), (5, self.screen_w - 5))
        sy = np.interp(y, (m, self.frame_h - m), (5, self.screen_h - 5))
        cur_x = self.prev_x + (sx - self.prev_x) / self.smoothing
        cur_y = self.prev_y + (sy - self.prev_y) / self.smoothing
        self.system.move_mouse(cur_x, cur_y)
        self.prev_x, self.prev_y = cur_x, cur_y

    def update(self, hand, now):
        scrolling = False
        pinching = False
        if hand is None:
            self._release()
            self.was_pinching = False
        else:
            pinching = hand.pinching
            scrolling = not pinching and not self.dragging and self._scroll_pose(hand)
            if not pinching:
                self.can_click = True

            if scrolling:
                self._scroll(hand)
            else:
                self.scroll_y, self.scroll_rest = None, 0.0
                self._pinch_and_move(hand, pinching, now)
            self.was_pinching = pinching

        m = self.margin
        return {
            "pinching": pinching,
            "dragging": self.dragging,
            "scrolling": scrolling,
            "action": self.last_action,
            # the part of the picture that reaches the whole screen, as shares of the picture
            "box": [m / self.frame_w, m / self.frame_h,
                    (self.frame_w - m) / self.frame_w, (self.frame_h - m) / self.frame_h],
        }

    def _scroll(self, hand):
        y = hand.tip[1]
        if self.scroll_y is not None:
            moved_up = (self.scroll_y - y) / self.frame_h          # hand up = page up
            self.scroll_rest += moved_up * self.scroll_speed * SCROLL_LINES_PER_FRAME_HEIGHT
            lines = int(self.scroll_rest)
            if lines:
                self.scroll_rest -= lines
                self.system.scroll(lines)
                self.last_action = "scroll"
        self.scroll_y = y

    def _pinch_and_move(self, hand, pinching, now):
        if not pinching:
            if self.was_pinching:                    # the pinch just opened
                if self.dragging:
                    self.dragging = False
                    self.system.mouse_up()
                    self.last_action = "drop"
                elif self.pending_click:
                    self.pending_click = False
                    if now - self.last_click >= self.click_cooldown:
                        self.system.click()
                        self.last_click = now
                        self.last_action = "click"
            self._follow(hand)
            return

        if not self.was_pinching:                    # the pinch just closed
            self.pending_click = self.can_click
            self.pinch_start = now
        elif self.pending_click and not self.dragging and now - self.pinch_start >= self.drag_hold:
            self.pending_click = False
            self.dragging = True
            self.system.mouse_down()
            self.last_action = "drag"
        if self.dragging:
            self._follow(hand)
