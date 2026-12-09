import numpy as np
from ..decode.demod import load_cf32


class FileSource:
    """Replays a .cf32 capture in chunks (for testing without hardware)."""
    def __init__(self, path, sample_rate=1_024_000, chunk_s=0.5):
        self.sample_rate, self.path, self.n = sample_rate, path, int(chunk_s * sample_rate)

    def chunks(self):
        iq = load_cf32(self.path)
        for i in range(0, len(iq), self.n):
            yield iq[i:i + self.n]
