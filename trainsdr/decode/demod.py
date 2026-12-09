"""IQ -> soft bit stream (FM discriminator + 1200 baud FFSK delay-multiply)."""
from __future__ import annotations

import numpy as np
import scipy.signal as sps

AUDIO_RATE = 54_000  # 45 samples per bit at 1200 baud
BIT_RATE = 1200
SPB = AUDIO_RATE // BIT_RATE  # 45
CHANNEL_CUTOFF = 8_000  # Hz either side of the tuned frequency


def load_cf32(path) -> np.ndarray:
    raw = np.fromfile(path, dtype="<f4")
    if raw.size % 2:
        raw = raw[:-1]
    return (raw[0::2] + 1j * raw[1::2]).astype(np.complex64)


def fm_demod(iq: np.ndarray, fs: float) -> np.ndarray:
    """Quadrature FM discriminator (Hz)."""
    d = iq[1:] * np.conj(iq[:-1])
    f = np.angle(d) * fs / (2 * np.pi)
    return np.concatenate([[f[0]], f])


def channel_filter(iq: np.ndarray, fs: float) -> np.ndarray:
    """Keep only the EOT channel. Without this the discriminator hears noise from the whole captured
    band and misses all but strong packets. The mean is removed because the dongle's DC spike sits
    inside the channel."""
    taps = sps.firwin(513, CHANNEL_CUTOFF, fs=fs)
    return sps.oaconvolve(iq - iq.mean(), taps, mode="same")


def to_audio(iq: np.ndarray, fs: float) -> np.ndarray:
    """Channel filter, FM demodulate and resample to AUDIO_RATE."""
    audio = fm_demod(channel_filter(iq, fs), fs)
    b, a = sps.butter(5, 15000 / (0.5 * fs), btype="low")
    audio = sps.lfilter(b, a, audio)
    from math import gcd
    g = gcd(AUDIO_RATE, int(round(fs)))
    return sps.resample_poly(audio, AUDIO_RATE // g, int(round(fs)) // g, window="hann")


def soft_bits_stream(audio: np.ndarray) -> np.ndarray:
    """Delay-multiply detector output at AUDIO_RATE. Sign encodes the bit
    (positive = 1 with the polarity used by the frame sync search; the sync
    search tries both polarities anyway)."""
    b, a = sps.butter(6, [800 / (AUDIO_RATE / 2), 2000 / (AUDIO_RATE / 2)], btype="bandpass")
    x = sps.lfilter(b, a, audio)
    delay = int(round(833e-6 * AUDIO_RATE))  # one bit period
    n = len(x) - delay
    prod = x[delay:delay + n] * x[:n]
    b, a = sps.butter(6, 1300 / (AUDIO_RATE / 2), btype="low")
    return sps.lfilter(b, a, prod)
