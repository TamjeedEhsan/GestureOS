class VirtualKeyboard:
    """An on-screen keyboard. Hover a key with the index finger and pinch to press it.

    It types into its own text (not into other programs).
    """

    def __init__(self, frame_w, top=70, key_h=60, frame_h=None):
        rows = ["QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"]
        key_w = frame_w // 11
        self.frame_w, self.frame_h = frame_w, frame_h
        self.keys = []

        for r, row in enumerate(rows):
            x0 = (frame_w - len(row) * key_w) // 2
            y1 = top + r * key_h
            for i, ch in enumerate(row):
                x1 = x0 + i * key_w
                self.keys.append((ch, x1, y1, x1 + key_w, y1 + key_h))

        y1 = top + 3 * key_h
        x0 = (frame_w - 7 * key_w) // 2
        self.keys.append(("SPACE", x0, y1, x0 + 5 * key_w, y1 + key_h))
        self.keys.append(("BACK", x0 + 5 * key_w, y1, x0 + 7 * key_w, y1 + key_h))

        self.text = ""
        self.hover = None
        self.was_pinching = False
        self.flash = 0      # counts down after a press, so the key can light up for a moment

    def activate(self):
        self.hover, self.was_pinching, self.flash = None, False, 0

    def deactivate(self):
        pass

    def layout(self):
        """Every key as [label, left, top, right, bottom], as shares of the picture (0 to 1).
        Needs frame_h."""
        return [[label, x1 / self.frame_w, y1 / self.frame_h, x2 / self.frame_w, y2 / self.frame_h]
                for label, x1, y1, x2, y2 in self.keys]

    def _key_at(self, x, y):
        for label, x1, y1, x2, y2 in self.keys:
            if x1 <= x < x2 and y1 <= y < y2:
                return label
        return None

    def _press(self, label):
        if label == "BACK":
            self.text = self.text[:-1]
        elif label == "SPACE":
            self.text += " "
        else:
            self.text += label

    def update(self, hand, now):
        if self.flash > 0:
            self.flash -= 1
        x, y, pinching = (hand.tip + (hand.pinching,)) if hand is not None else (-1, -1, False)

        pressed = None
        if not pinching:
            self.hover = self._key_at(x, y)
        elif not self.was_pinching and self.hover:
            pressed = self.hover
            self._press(pressed)
            self.flash = 6
        self.was_pinching = pinching
        return {"hover": self.hover, "text": self.text, "pressed": pressed, "flash": self.flash}
