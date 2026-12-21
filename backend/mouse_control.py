import numpy as np


class MouseController:
    """Moves the real mouse with the index finger. Pinching thumb and index clicks."""

    def __init__(self, frame_w, frame_h, system, margin=100, smoothing=5):
        self.frame_w, self.frame_h = frame_w, frame_h
        self.system = system
        self.margin = margin          # the edge of the picture that the fingertip cannot reach
        self.smoothing = smoothing    # higher = slower, steadier cursor
        self.screen_w = self.screen_h = 0
        self.prev_x = self.prev_y = 0
        self.was_pinching = False
        self.can_click = False
    def activate(self):
        self.screen_w, self.screen_h = self.system.screen_size()
        self.prev_x, self.prev_y = self.system.mouse_position()
        self.was_pinching = False
        self.can_click = False        # a pinch that is already closed when the mode starts is not a click:
                                      # the hand has to open (be seen not pinching) first

    def deactivate(self):
        pass

    def update(self, hand, now):
        pinching = False
        if hand is not None:
            x, y = hand.tip
            pinching = hand.pinching
            sx = np.interp(x, (self.margin, self.frame_w - self.margin), (5, self.screen_w - 5))
            sy = np.interp(y, (self.margin, self.frame_h - self.margin), (5, self.screen_h - 5))

            if not pinching:
                self.can_click = True
                cur_x = self.prev_x + (sx - self.prev_x) / self.smoothing
                cur_y = self.prev_y + (sy - self.prev_y) / self.smoothing
                self.system.move_mouse(cur_x, cur_y)
                self.prev_x, self.prev_y = cur_x, cur_y
            elif not self.was_pinching and self.can_click:
                self.system.click()
            self.was_pinching = pinching

        m = self.margin
        return {
            "pinching": pinching,
            # the part of the picture that reaches the whole screen, as shares of the picture
            "box": [m / self.frame_w, m / self.frame_h,
                    (self.frame_w - m) / self.frame_w, (self.frame_h - m) / self.frame_h],
        }
