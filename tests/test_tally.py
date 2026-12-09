from trainsdr.tally import Tally


def test_counts_separate_transmissions_per_unit_and_resets():
    t = [0.0]
    tally = Tally(clock=lambda: t[0])

    def at(now, unit):
        t[0] = now
        return tally.add(unit)

    assert at(0, 1) == 1
    assert at(0.5, 1) is None  # the overlapping window: same transmission
    assert at(20, 1) == 2
    assert at(30, 2) == 1     # another unit has its own count
    assert at(80, 1) == 3
    assert at(80 + 1801, 1) == 1
