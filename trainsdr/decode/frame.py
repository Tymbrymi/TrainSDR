"""Bit stream -> validated EOT packets (sync search, BCH check, field decode)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from . import demod

SYNC = (1, 1, 1, 0, 0, 0, 1, 0, 0, 1, 0)  # 11-bit frame sync as it appears in this bit stream
GEN = 0b1111000001011001111  # x^18+x^17+x^16+x^15+x^9+x^7+x^6+x^3+x^2+x+1
CIPHER = 0x3BB5  # constant XORed into the check bits (determined empirically)
BLOCK_BITS = 64


def _rem(v: int) -> int:
    for i in range(62, 17, -1):
        if v >> i & 1:
            v ^= GEN << (i - 18)
    return v


def _int(bits) -> int:
    v = 0
    for b in bits:
        v = (v << 1) | int(b)
    return v


def check_syndrome(block) -> int:
    """0 means the 63 data+check bits form a valid codeword."""
    return _rem(_int(block[:45]) << 18) ^ _int(block[45:63][::-1]) ^ CIPHER


def correct_single(block) -> Optional[list]:
    """Return a corrected copy if flipping exactly one of the 63 bits fixes it."""
    blk = [int(b) for b in block]
    for i in range(63):
        blk[i] ^= 1
        if check_syndrome(blk) == 0:
            return blk
        blk[i] ^= 1
    return None


def _field(bits, start, n) -> int:
    return sum(int(bits[start + i]) << i for i in range(n))


@dataclass(frozen=True)
class Packet:
    chaining: int
    msg_type: int
    battery_status: int
    unit_id: int
    brake_pressure: int
    battery_charge: int
    discretionary: int
    valve: int
    confirmation: int
    turbine: int
    motion: int
    marker_battery: int
    marker_light: int
    corrected: bool = False

    def summary(self) -> str:
        return f"EOT {self.unit_id}: brake {self.brake_pressure} psi, motion {'yes' if self.motion else 'no'}"


def parse_block(block, corrected=False) -> Packet:
    f = [(2,), (3,), (2,), (17,), (7,), (7,), (1,), (1,), (1,), (1,), (1,), (1,), (1,)]
    vals, pos = [], 0
    for (n,) in f:
        vals.append(_field(block, pos, n))
        pos += n
    return Packet(*vals, corrected=corrected)


def find_packets(soft: np.ndarray, allow_correction: bool = False) -> list[Packet]:
    """Search every sample phase and both polarities for sync + valid BCH block."""
    spb = demod.SPB
    found: dict[tuple, Packet] = {}
    sync = np.array(SYNC)
    for off in range(spb):
        raw = (soft[off::spb] > 0).astype(np.int8)
        if len(raw) < 80:
            continue
        for pol in (0, 1):
            bits = raw ^ pol
            win = np.lib.stride_tricks.sliding_window_view(bits, len(SYNC))
            hits = np.nonzero((win == sync).all(axis=1))[0]
            for i in hits:
                blk = bits[i + 11:i + 11 + BLOCK_BITS]
                if len(blk) < BLOCK_BITS:
                    continue
                if check_syndrome(blk) == 0:
                    pkt = parse_block(blk)
                elif allow_correction:
                    fixed = correct_single(blk)
                    if fixed is None:
                        continue
                    pkt = parse_block(fixed, corrected=True)
                else:
                    continue
                key = (pkt.unit_id, pkt.brake_pressure, pkt.battery_charge, pkt.motion)
                if key not in found or (found[key].corrected and not pkt.corrected):
                    found[key] = pkt
    return list(found.values())


def decode_iq(iq: np.ndarray, fs: float, allow_correction: bool = False) -> list[Packet]:
    audio = demod.to_audio(iq, fs)
    soft = demod.soft_bits_stream(audio)
    return find_packets(soft, allow_correction)
