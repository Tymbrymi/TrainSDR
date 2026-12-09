import logging, queue, threading, time
import numpy as np

log = logging.getLogger("trainsdr.rtl")

CLIP_LEVEL = 0.99      # |I| or |Q| at/above this is a saturated 8-bit sample (full scale is ~1.0)
CLIP_FRACTION = 1e-3   # a chunk is "clipped" if more than 0.1% of its samples saturate
CLIP_CHUNKS = 3        # consecutive clipped chunks (~1.5 s) before stepping the gain down


def clip_fraction(x, level=CLIP_LEVEL):
    """Fraction of samples whose I or Q component is saturated."""
    return float(np.mean((np.abs(x.real) >= level) | (np.abs(x.imag) >= level)))


def lower_gain(current, valid):
    """Next valid tuner gain below `current`, or None if already at the lowest."""
    lower = [g for g in sorted(valid) if g < float(current) - 1e-6]
    return lower[-1] if lower else None


class RtlSdrSource:
    """Live RTL-SDR source. A reader thread feeds a queue so decoding never blocks the dongle.
    Reconnects automatically if the device drops."""
    def __init__(self, freq=457.9375e6, sample_rate=1_024_000, gain="auto", ppm=0, chunk_s=0.5,
                 clip_stepdown=False, monitor=None):
        self.monitor = monitor
        self.freq, self.sample_rate, self.gain, self.ppm = freq, sample_rate, gain, ppm
        self.clip_stepdown = clip_stepdown
        self.clipping = False
        self.n = int(chunk_s * sample_rate)
        self.q = queue.Queue(maxsize=40)
        self._stop = threading.Event()

    def _open(self):
        from rtlsdr import RtlSdr
        sdr = RtlSdr()
        sdr.sample_rate, sdr.center_freq = self.sample_rate, self.freq
        if self.ppm:
            sdr.freq_correction = self.ppm
        sdr.gain = self.gain if self.gain == "auto" else float(self.gain)
        return sdr

    def _reader(self):
        while not self._stop.is_set():
            sdr = None
            try:
                sdr = self._open()
                sdr.read_samples(self.n)  # discard startup transient
                log.info("RTL-SDR open: %.4f MHz, gain %s", self.freq / 1e6, self.gain)
                valid, clipped = list(sdr.valid_gains_db), 0
                while not self._stop.is_set():
                    x = sdr.read_samples(self.n).astype(np.complex64)
                    cf = clip_fraction(x)
                    clipped = clipped + 1 if cf > CLIP_FRACTION else 0
                    self.clipping = clipped > 0
                    if clipped == 1:
                        log.warning("ADC clipping: %.2f%% of samples saturated at gain %s dB (gain too high?)",
                                    100 * cf, self.gain)
                    if clipped >= CLIP_CHUNKS and self.clip_stepdown and self.gain != "auto":
                        g = lower_gain(self.gain, valid)
                        if g is not None:
                            log.warning("sustained clipping; stepping gain down %s -> %s dB", self.gain, g)
                            self.gain = g
                            break  # gain can only be set once per open: leave the loop to reopen
                        clipped = 0
                    try:
                        self.q.put_nowait(x)
                    except queue.Full:
                        log.warning("decoder behind; dropped a chunk")
            except Exception as e:
                log.error("RTL-SDR error (%s); retrying in 5 s", e)
                time.sleep(5)
            finally:
                if sdr is not None:
                    try: sdr.close()
                    except Exception: pass

    def chunks(self):
        threading.Thread(target=self._reader, daemon=True).start()
        try:
            while True:
                try:
                    x = self.q.get(timeout=1)
                except queue.Empty:
                    if self.monitor:
                        self.monitor.tick()
                    continue
                if self.monitor:
                    self.monitor.data()
                yield x
        finally:
            self._stop.set()
