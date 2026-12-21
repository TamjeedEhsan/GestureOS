import mode_settings


class MediaController:
    """Hold a hand shape for a moment to play/pause, skip, or go back."""

    GESTURES = {
        (1, 1, 1, 1): ("Play/Pause", "playpause"),
        (1, 0, 0, 0): ("Next track", "nexttrack"),
        (1, 1, 0, 0): ("Previous track", "prevtrack"),
    }
    MESSAGE_SECONDS = 1.5

    def __init__(self, system, hold_time=0.7, cooldown=1.5):
        self.system = system
        self.hold_time = hold_time
        self.cooldown = cooldown
        self.reset()

    def configure(self, **values):
        for name, value in mode_settings.validate("media", values).items():
            if name == "hold_seconds":
                self.hold_time = value

    def reset(self):
        self.current = None
        self.start = 0
        self.progress = 0
        self.last_trigger = float("-inf")
        self.message = ""
        self.msg_time = float("-inf")
        self.seen_other_shape = False   # a hand that already holds a command shape when the mode starts
                                        # does nothing until it has shown a different shape

    def activate(self):
        self.reset()

    def deactivate(self):
        self.reset()

    def update(self, hand, now):
        fingers = hand.fingers if hand is not None else [0, 0, 0, 0, 0]
        gesture = self.GESTURES.get(tuple(fingers[1:]))
        if gesture is None and hand is not None:
            self.seen_other_shape = True
        if not self.seen_other_shape:
            gesture = None

        if gesture is None or now - self.last_trigger < self.cooldown:
            self.current, self.progress = None, 0
        else:
            if gesture != self.current:
                self.current, self.start = gesture, now
            self.progress = min((now - self.start) / self.hold_time, 1)
            if self.progress >= 1:
                self.system.press_key(gesture[1])
                self.last_trigger = now
                self.message, self.msg_time = gesture[0], now
                self.current, self.progress = None, 0

        shown = self.message if now - self.msg_time < self.MESSAGE_SECONDS else ""
        return {"gesture": self.current[0] if self.current else None,
                "progress": self.progress, "message": shown}
