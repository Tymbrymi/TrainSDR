from pathlib import Path

from trainsdr import benchmark

CAP = Path(__file__).resolve().parent.parent / "samples"


def test_regression_floor():
    det, tot, wrong = benchmark.run(CAP)
    assert wrong == 0 and det == tot
