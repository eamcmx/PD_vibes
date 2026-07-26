"""
Quality checks on the rendered MP3s.

    python3 verify.py                # every mp3 in this directory
    python3 verify.py 05-cadence-100.mp3

Checks that matter for this album:
  * duration matches intent
  * no clipping, sane peak and RMS
  * MONO CORRELATION -- anything below ~0.7 phase-cancels on a phone speaker
  * for cueing tracks, the detected tempo matches the intended BPM and the
    beat interval doesn't drift
"""

import os
import re
import subprocess
import sys
import wave

import numpy as np
import imageio_ffmpeg

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 44100


def decode(mp3):
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tmp = mp3 + ".check.wav"
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", mp3,
                    "-ar", str(SR), "-ac", "2", tmp], check=True)
    with wave.open(tmp) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    os.remove(tmp)
    return a.astype(np.float64).reshape(-1, 2) / 32768.0


def onsets(mono):
    """Onset times via half-wave-rectified energy flux."""
    hop = 256
    n = len(mono) // hop
    env = np.abs(mono[:n * hop].reshape(n, hop)).max(axis=1)
    flux = np.maximum(np.diff(env, prepend=env[0]), 0)
    thr = flux.mean() + 2.5 * flux.std()
    peaks = np.where(flux > thr)[0]
    if len(peaks) < 8:
        return np.array([])
    keep = [peaks[0]]
    for p in peaks[1:]:
        if (p - keep[-1]) * hop / SR > 0.040:
            keep.append(p)
    return np.array(keep) * hop / SR


def check_grid(mono, bpm, tol=0.025):
    """
    Measure the beat against the grid it is SUPPOSED to be on, rather than
    inferring tempo from inter-onset intervals. Interval statistics are
    useless here: the accent's low thump and the bed both trip the onset
    detector, so extra detections inflate apparent jitter even when every
    beat is mathematically exact.

    Returns (coverage, phase_rms_ms, n_onsets) where coverage is the fraction
    of expected beats that have an onset within `tol`.
    """
    t = onsets(mono)
    if t.size < 8:
        return None, None, 0
    period = 60.0 / bpm
    # circular mean of onset phase -> constant offset (encoder delay, fade-in)
    ang = 2 * np.pi * np.mod(t, period) / period
    offset = np.angle(np.exp(1j * ang).mean()) / (2 * np.pi) * period

    dur = len(mono) / SR
    grid = np.arange(0, dur, period) + offset
    grid = grid[(grid > 1.0) & (grid < dur - 1.0)]
    idx = np.searchsorted(t, grid)
    idx = np.clip(idx, 1, len(t) - 1)
    near = np.where(np.abs(t[idx] - grid) < np.abs(t[idx - 1] - grid),
                    t[idx], t[idx - 1])
    dev = near - grid
    hit = np.abs(dev) < tol
    cov = hit.mean()
    rms = float(np.sqrt((dev[hit] ** 2).mean()) * 1000) if hit.any() else None
    return cov, rms, t.size


def check(path):
    st = decode(path)
    mono = st.mean(axis=1)
    n = len(mono)
    dur = n / SR
    peak = np.abs(st).max()
    lo, hi = int(0.20 * n), int(0.80 * n)
    rms = np.sqrt((mono[lo:hi] ** 2).mean())
    corr = np.corrcoef(st[:, 0], st[:, 1])[0, 1]
    clipped = int((np.abs(st) >= 0.999).sum())

    # level stability over the sustained section, 1s buckets
    seg = mono[lo:hi]
    m = (len(seg) // SR) * SR
    b = np.sqrt((seg[:m].reshape(-1, SR) ** 2).mean(axis=1))
    bdb = 20 * np.log10(np.maximum(b, 1e-9))
    swing = bdb.max() - bdb.min()
    # A track that is meant to fall away (Descent) will show a large swing by
    # design. Detect a deliberate monotonic arc and don't flag it as a fault.
    trend = np.corrcoef(np.arange(len(bdb)), bdb)[0, 1]
    descending = trend < -0.85

    name = os.path.basename(path)
    flags = []
    if clipped:
        flags.append(f"CLIPPING({clipped})")
    if corr < 0.70:
        flags.append(f"MONO-RISK(corr={corr:.2f})")
    if peak > 0.995:
        flags.append("PEAK")
    if swing > 14 and not descending:
        flags.append(f"SWING({swing:.0f}dB)")

    bpm_s = ""
    want = re.search(r"cadence-(\d+)", name)
    if want or "unfreeze" in name or "motion" in name:
        expect = (int(want.group(1)) if want
                  else (110 if "unfreeze" in name else 128))
        cov, prms, nb = check_grid(mono, expect)
        if cov is None:
            flags.append("NO-BEAT-DETECTED")
        else:
            bpm_s = (f"  grid {expect}bpm: {cov*100:5.1f}% of beats hit, "
                     f"phase rms {prms:4.1f}ms, {nb} onsets")
            if cov < 0.98:
                flags.append(f"BEATS-MISSING({cov*100:.0f}%)")
            if prms > 12:
                flags.append(f"PHASE-DRIFT({prms:.0f}ms)")

    print(f"{name:24} {dur/60:5.2f}min  peak {20*np.log10(peak):6.2f}dB  "
          f"rms {20*np.log10(rms):6.1f}dB  corr {corr:5.2f}  "
          f"swing {swing:4.1f}dB{'*' if descending else ' '}"
          f"{bpm_s}   {'OK' if not flags else ' '.join(flags)}")
    return not flags


def main():
    args = sys.argv[1:]
    files = ([os.path.join(HERE, a) for a in args] if args else
             sorted(os.path.join(HERE, f) for f in os.listdir(HERE)
                    if f.endswith(".mp3")))
    ok = all([check(f) for f in files])
    print("\n" + ("all checks passed" if ok else "*** ISSUES ABOVE ***"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
