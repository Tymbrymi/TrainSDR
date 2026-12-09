import numpy as np
from trainsdr.sources.rtl import clip_fraction, lower_gain

VALID = [0.0, 20.7, 40.2, 42.1, 49.6]


def test_clip_fraction_none_and_some():
    x = (np.random.default_rng(0).standard_normal(10000) * 0.05
         + 1j * np.random.default_rng(1).standard_normal(10000) * 0.05).astype(np.complex64)
    assert clip_fraction(x) == 0.0
    x[:100] = 1.0 + 0j
    x[100:150] = 0.1 - 1.0j
    assert abs(clip_fraction(x) - 0.015) < 1e-9


def test_lower_gain_steps_down_and_stops():
    assert lower_gain(42.1, VALID) == 40.2
    assert lower_gain("42.1", VALID) == 40.2
    assert lower_gain(0.0, VALID) is None
