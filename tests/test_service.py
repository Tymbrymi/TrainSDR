import numpy as np

from trainsdr import service
from trainsdr.decode.demod import load_cf32
from trainsdr.sources import FileSource
from trainsdr.tally import Tally


class Fake:
    def __init__(self): self.events, self.bursts = [], 0
    def event(self, packet, snr, count): self.events.append((packet.unit_id, count)); return True
    def burst(self): self.bursts += 1


def test_replay_publishes_the_packet_and_counts_bursts():
    f = Fake()
    service.run(FileSource("samples/eot_4643___457.938M_1024k.cf32"), f, f)
    assert f.events and {u for u, _ in f.events} == {4643}
    assert f.bursts >= 1


class NoiseSource:
    """Synthetic complex Gaussian noise, delivered in 0.5 s chunks."""
    sample_rate = 1024000

    def __init__(self, seconds, seed):
        self.n, self.rng = int(seconds * 2), np.random.default_rng(seed)

    def chunks(self):
        m = self.sample_rate // 2
        for _ in range(self.n):
            yield (self.rng.standard_normal(m) + 1j * self.rng.standard_normal(m)).astype(np.complex64) * 0.1


def test_noise_does_not_pass_the_gate_or_publish():
    f = Fake()
    for seed in range(5):
        service.run(NoiseSource(60, seed), f, f)  # default gate, as in live use
    assert f.events == []


def test_unreadable_capture_stays_silent():
    f = Fake()
    service.run(FileSource("samples/unreadable___457.938M_1024k.cf32"), f)
    assert f.events == []


def transmission():
    """0.35 s of a real capture around its burst (unit 4643)."""
    x = load_cf32("samples/eot_4643___457.938M_1024k.cf32")
    power = np.convolve(np.abs(x[::1024]) ** 2, np.ones(220), mode="valid")  # 220 ms sliding energy
    start = max(0, int(np.argmax(power)) * 1024 - 65_000)
    return x[start:start + 358_400]


class Stream:
    """Quiet noise with transmissions placed at the given times, in 0.5 s chunks."""
    sample_rate = 1_024_000

    def __init__(self, packet, starts, seconds=4.0):
        rng = np.random.default_rng(0)
        n = int(seconds * self.sample_rate)
        level = np.sqrt(np.percentile(np.abs(packet) ** 2, 10) / 2)
        self.x = ((rng.standard_normal(n) + 1j * rng.standard_normal(n)) * level).astype(np.complex64)
        self.position = 0.0  # stream time, so the tally sees real spacing during a replay
        for t in starts:
            i = int(t * self.sample_rate)
            self.x[i:i + len(packet)] = packet

    def chunks(self):
        for i in range(0, len(self.x), 512_000):
            self.position = i / self.sample_rate
            yield self.x[i:i + 512_000]


def replay(starts, seconds=4.0):
    f, stream = Fake(), Stream(transmission(), starts, seconds)
    service.run(stream, f, tally=Tally(clock=lambda: stream.position))
    return f.events


def test_one_message_wherever_the_packet_falls_against_the_blocks():
    for step in range(10):  # start offsets across one whole 0.5 s block
        events = replay([1.0 + step * 0.05])
        assert events == [(4643, 1)], f"offset {step * 50} ms: {events}"


def test_the_next_transmission_gets_its_own_message():
    for first in (1.0, 1.3, 1.4):
        events = replay([first, first + 5.0], seconds=8.0)  # closest repeat seen live: 5 s
        assert events == [(4643, 1), (4643, 2)], f"first at {first}: {events}"
