"""Decode every capture listed in truth.csv and compare with the expected unit ID and brake pressure."""
from __future__ import annotations

import csv
from pathlib import Path

from .decode import demod, frame

FS = 1_024_000


def run(directory: Path, allow_correction: bool = False, verbose: bool = False):
    directory = Path(directory)
    detected = wrong = 0
    rows = list(csv.DictReader(open(directory / "truth.csv")))
    for r in rows:
        iq = demod.load_cf32(directory / r["filename"])
        pkts = frame.decode_iq(iq, FS, allow_correction)
        want = (int(r["unit_id"]), int(r["brake_pressure"]))
        match = [p for p in pkts if (p.unit_id, p.brake_pressure) == want]
        bad = [p for p in pkts if (p.unit_id, p.brake_pressure) != want]
        detected += bool(match)
        wrong += len(bad)
        if verbose:
            print(f"{r['filename']} want {want} -> "
                  f"{'OK' if match else 'MISS'}"
                  + "".join(f" WRONG{(p.unit_id, p.brake_pressure)}" for p in bad)
                  + "".join(" (corrected)" for p in match if p.corrected))
    return detected, len(rows), wrong


if __name__ == "__main__":
    import sys
    d = Path(sys.argv[1] if len(sys.argv) > 1 else "samples")
    det, tot, wr = run(d, verbose=True)
    print(f"detected {det}/{tot}, wrong {wr}")
