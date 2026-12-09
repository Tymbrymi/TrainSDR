"""Glue: source chunks -> burst gate -> decode (previous+current chunk) -> publish."""
import logging
import numpy as np
from scipy.signal import firwin, lfilter
from .decode import decode_iq
from .tally import Tally

log = logging.getLogger("trainsdr")


_TAPS = {}


def lowpass_50k(x, fs):
    """50 kHz low-pass, so the burst gate looks only at the neighbourhood of the channel."""
    taps = _TAPS.get(fs)
    if taps is None:
        taps = _TAPS[fs] = firwin(101, 50e3, fs=fs)
    return lfilter(taps, 1.0, x)


def burst_snr(chunk, fs):
    """Signal-presence metric: mean power / 20th-percentile power
    of the channel-filtered chunk. Pure noise sits near 4.6; a transmission pushes it well above."""
    p = np.abs(lowpass_50k(chunk, fs)) ** 2
    return float(p.mean() / max(np.percentile(p, 20), 1e-20))


def run(source, publisher=None, monitor=None, on_packet=None, snr_threshold=6.0, tally=None):
    """Decode a sliding window of two chunks so packets split across a boundary are caught."""
    tally = tally or Tally()
    prev, prev_snr, in_burst = None, 0.0, False
    for chunk in source.chunks():
        window = chunk if prev is None else np.concatenate([prev, chunk])
        snr = burst_snr(chunk, source.sample_rate)
        gate = max(snr, prev_snr)
        prev, prev_snr = chunk, snr
        # Front-end gate: only run the decoder when a transmission is actually present.
        if snr_threshold is not None and gate < snr_threshold:
            in_burst = False
            continue
        log.info("burst: snr %.1f", gate)
        if monitor and not in_burst:
            monitor.burst()
        in_burst = True
        # Single-bit correction stays off live: on noise it multiplies false passes ~64x.
        for p in decode_iq(window, source.sample_rate, allow_correction=False):
            log.info("packet: %s", p.summary())
            if on_packet: on_packet(p)
            count = tally.add(p.unit_id)  # None: the same transmission again
            if publisher and count is not None:
                publisher.event(p, gate, count)
