from trainsdr import calibrate


ROWS = [(0.0, 3.1e-5, .01, 6), (20.7, 3.2e-5, .01, 6), (40.2, 1.0e-4, .04, 6),
        (42.1, 1.4e-4, .05, 6), (49.6, 7.4e-4, .11, 6)]


def test_pick_lowest_gain_reaching_target():
    assert calibrate.pick(ROWS) == 42.1


def test_pick_falls_back_to_highest():
    assert calibrate.pick(ROWS, target=1.0) == 49.6


def test_pick_ignores_rows_without_quiet_chunks():
    rows = [(10.0, float("nan"), 0.5, 0), (20.0, 2e-4, .1, 5)]
    assert calibrate.pick(rows) == 20.0


def test_save_load_gain(tmp_path):
    f = tmp_path / "g.txt"
    assert calibrate.load_gain(f) is None
    calibrate.save_gain(42.1, f)
    assert calibrate.load_gain(f) == 42.1
