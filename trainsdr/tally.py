"""Count how many times each unit has been received while it is passing."""
import time


class Tally:
    """add() returns the number of separate transmissions of a unit received so far, or None for a decode
    that belongs to a transmission already counted.

    Decodes closer together than `separation` are one transmission: it carries its data twice, and the
    sliding window sees each copy up to twice. The count starts again after `reset_after` seconds
    without that unit.
    """
    def __init__(self, reset_after=1800, separation=3, clock=time.monotonic):
        self.reset_after, self.separation, self.clock = reset_after, separation, clock
        self.units = {}  # unit -> (count, time of the latest decode)

    def add(self, unit_id):
        now = self.clock()
        count, last = self.units.get(unit_id, (0, None))
        if last is None or now - last > self.reset_after:
            count = 1
        elif now - last > self.separation:
            count += 1
        else:
            self.units[unit_id] = (count, now)
            return None
        self.units[unit_id] = (count, now)
        return count
