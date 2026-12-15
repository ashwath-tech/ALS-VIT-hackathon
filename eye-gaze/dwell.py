"""Time-based selection. None means tracking lost, zero means observed neutral."""
class Dwell:
    def __init__(self, seconds):
        self.seconds = seconds
        self.locked = None
        self.last = None
        self.candidate = None
        self.start = None
        self.progress = 0.

    def update(self, now, tile, *, can_commit=True):
        self.progress = 0.
        if (self.last is None or not 0 < now - self.last <= .25
                or tile != self.candidate or tile is None):
            self.start = now
        self.last, self.candidate = now, tile
        elapsed = now - self.start
        if self.locked is not None:
            if tile is None or tile == self.locked or elapsed < .2:
                return None
            self.locked = None
        if tile and elapsed >= .2:
            self.progress = min(1., elapsed / self.seconds)
            if elapsed >= self.seconds and can_commit:
                self.locked = tile
                return tile
        return None
