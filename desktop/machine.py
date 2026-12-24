"""Dictation trigger state machine. Pure logic: no Windows, Qt or audio imports.

Modes
- smart:  hold longer than ``tap_ms`` = push-to-talk; a shorter tap latches
          into continuous recording that the next press ends.
- hold:   recording lasts exactly while the key is held.
- toggle: one press starts, the next press stops.

Every method returns a list of commands for the caller to execute:
("start", action), ("latched",), ("stop",), ("cancel",), ("pause",), ("resume",).
"""

SMART, HOLD, TOGGLE = "smart", "hold", "toggle"
MODES = (SMART, HOLD, TOGGLE)
VOICE_ACTIONS = ("voice", "bars", "edit")
TAP_MS = 350


class DictationMachine:
    def __init__(self, mode=SMART, tap_ms=TAP_MS):
        self.mode = mode if mode in MODES else SMART
        self.tap_ms = tap_ms
        self.state = "idle"
        self.action = None
        self.latched = False
        self.paused = False
        self.pressed_at = 0
        self.down = set()

    @property
    def recording(self):
        return self.state == "recording"

    def set_mode(self, mode):
        if mode in MODES:
            self.mode = mode

    def press(self, action, now_ms):
        if action not in VOICE_ACTIONS:
            return []
        if action in self.down:  # key auto-repeat
            return []
        self.down.add(action)
        if self.state == "idle":
            self.state = "recording"
            self.action = action
            self.latched = self.paused = False
            self.pressed_at = now_ms
            return [("start", action)]
        if self.state == "recording" and (self.latched or self.mode == TOGGLE):
            self.state = "processing"
            return [("stop",)]
        return []

    def release(self, action, now_ms):
        self.down.discard(action)
        if self.state != "recording" or action != self.action or self.latched:
            return []
        if self.mode == HOLD:
            self.state = "processing"
            return [("stop",)]
        if self.mode == TOGGLE:
            self.latched = True
            return [("latched",)]
        if now_ms - self.pressed_at < self.tap_ms:
            self.latched = True
            return [("latched",)]
        self.state = "processing"
        return [("stop",)]

    def force_stop(self):
        """Stop from outside the keyboard (max duration, UI button)."""
        if self.state != "recording":
            return []
        self.state = "processing"
        return [("stop",)]

    def toggle_pause(self):
        """Pausing also frees the user's finger: a held recording is latched."""
        if self.state != "recording":
            return []
        self.paused = not self.paused
        out = [("pause",) if self.paused else ("resume",)]
        if not self.latched:
            self.latched = True
            out.insert(0, ("latched",))
        return out

    def cancel(self):
        if self.state != "recording":
            return []
        self.state = "processing"
        return [("cancel",)]

    def finished(self):
        """The session has fully ended (inserted, failed or cancelled)."""
        self.paused = False
        self.state = "idle"
        self.action = None
        self.latched = False
