"""Offline activity core SW-001. Inputs are samples; outputs are partner cues only."""


class Profile:
    def __init__(self, debounce_ms=60, quiet_ms=800):
        for value in (debounce_ms, quiet_ms):
            if type(value) is not int or value < 1:
                raise ValueError("Timing must be positive whole milliseconds")
        self.debounce_ms = debounce_ms
        self.quiet_ms = quiet_ms


class Contact:
    """Require a stable release before each stable press, including at startup."""

    def reset(self):
        self.level = None
        self.armed = False

    def sample(self, now, level, delay):
        if self.level != level:
            self.level = level
            self.changed = now
        if now - self.changed < delay:
            return False
        if not level:
            self.armed = True
        elif self.armed:
            self.armed = False
            return True
        return False


class Pig:
    activities = ("hello", "more", "turns")

    def __init__(self, profile=None):
        self.profile = profile or Profile()
        self.contacts = (Contact(), Contact())
        self.last_ms = -1
        self.enter("rest")

    def enter(self, state):
        self.state = state
        self.until = None
        self.turn = "partner"
        self.activity = None
        self.reset_contacts()

    def reset_contacts(self):
        for contact in self.contacts:
            contact.reset()

    def step(self, now, *, touch=False, switch=False, staff=None,
             stop=False, fault=False, finished=False):
        """Sample all levels together. staff is a trusted one-shot adult event."""
        if stop or fault or type(now) is not int or now < 0 or now < self.last_ms:
            self.enter("stopped")
            return None
        self.last_ms = now
        if self.state == "stopped":
            if staff == "clear":
                self.enter("rest")
            return None
        if finished:
            if self.state != "floor_disarmed":
                self.enter("rest")
            return None
        if staff in ("floor", "tray"):
            self.enter("floor_disarmed" if staff == "floor" else "rest")
            return None
        if self.state == "floor_disarmed":
            return None
        if staff == "goodbye" and self.activity == "hello":
            self.enter("rest")
            return ("Say goodbye", "partner")
        if staff in self.activities:
            self.enter("ready")
            self.activity = staff
            return None
        if self.state == "quiet":
            if now < self.until:
                return None
            self.state = "ready"
            self.until = None
            self.reset_contacts()
        if self.state != "ready":
            return None

        # Always consume both edges so simultaneous inputs give only one cue.
        pet = self.contacts[0].sample(now, touch, self.profile.debounce_ms)
        access = self.contacts[1].sample(now, switch, self.profile.debounce_ms)
        source = None
        if staff == "partner":
            source = "partner"
        elif staff == "relay":
            source = "staff-relayed choice"
        elif pet or access:
            source = "touch" if pet else "switch"
        if self.activity == "turns":
            if staff == "pass":
                self.turn = "student" if self.turn == "partner" else "partner"
                self.reset_contacts()
                return None
            if (self.turn == "partner") != (source == "partner"):
                return None
        if source is None:
            return None
        cue = {"hello": "Say hello", "more": "Repeat the familiar greeting",
               "turns": "Give the shared greeting"}[self.activity]
        if self.activity == "turns":
            self.turn = "student" if self.turn == "partner" else "partner"
        self.state = "quiet"
        self.until = now + self.profile.quiet_ms
        return (cue, source)
