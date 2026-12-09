"""One-time gain calibration.

Sweeps the tuner's gain steps, measures the quiet-channel noise power at each, and picks the lowest
gain whose noise reaches TARGET_POWER: noise of ~1 ADC count rms per component (2*(1/128)^2), i.e.
just above the 8-bit quantisation floor. Lower gain wastes sensitivity; higher gain only brings the
clipping risk closer when a train passes nearby.

Notes: below that level the 20th-percentile power is pinned at the quantisation floor, so the
mean power of burst-free chunks is used. The dongle is reopened for each gain step because setting a
new gain on an open device is unreliable on some drivers (LIBUSB_ERROR_PIPE)."""
import logging
import numpy as np
from .service import burst_snr

log = logging.getLogger("trainsdr.calibrate")

TARGET_POWER = 2 * (1 / 128) ** 2  # ~0.000122


def _gain_steps(freq, sample_rate):
    from rtlsdr import RtlSdr
    sdr = RtlSdr()
    try:
        return sorted(sdr.valid_gains_db)
    finally:
        sdr.close()


def measure(freq=457.9375e6, sample_rate=1_024_000, ppm=0, chunk_s=0.5, chunks_per_gain=6,
            snr_threshold=8.0, min_gain=0.0):
    """Return [(gain_db, quiet_mean_power, peak_amplitude, quiet_chunks)] for each gain step."""
    from rtlsdr import RtlSdr
    n = int(chunk_s * sample_rate)
    rows = []
    for g in _gain_steps(freq, sample_rate):
        if g < min_gain:
            continue
        sdr = RtlSdr()
        try:
            sdr.sample_rate, sdr.center_freq = sample_rate, freq
            if ppm:
                sdr.freq_correction = ppm
            sdr.gain = g
            sdr.read_samples(n)  # settle
            powers, peak = [], 0.0
            for _ in range(chunks_per_gain):
                x = sdr.read_samples(n).astype(np.complex64)
                peak = max(peak, float(max(np.abs(x.real).max(), np.abs(x.imag).max())))
                if burst_snr(x, sample_rate) >= snr_threshold:
                    continue  # a transmission, not the noise floor
                powers.append(float(np.mean(np.abs(x) ** 2)))
        finally:
            sdr.close()
        rows.append((g, float(np.median(powers)) if powers else float("nan"), peak, len(powers)))
        log.info("gain %5.1f dB: noise power %.6f  peak %.3f  quiet chunks %d/%d",
                 *rows[-1], chunks_per_gain)
    return rows


def pick(rows, target=TARGET_POWER):
    """Lowest gain whose quiet noise power reaches the target; else the highest measured."""
    for g, power, _, quiet in rows:
        if quiet and power >= target:
            return g
    return rows[-1][0]


GAIN_FILE = "trainsdr_gain.txt"


def save_gain(g, path=GAIN_FILE):
    with open(path, "w") as f:
        f.write(f"{g}\n")


def load_gain(path=GAIN_FILE):
    """Saved calibrated gain in dB, or None."""
    try:
        return float(open(path).read().strip())
    except (OSError, ValueError):
        return None
