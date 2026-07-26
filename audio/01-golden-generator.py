"""
Golden Ratio Frequency — a 12-minute drone.

Every structural decision in this piece is derived from phi (1.6180339887...):
  * the partial stack is phi-scaled rather than integer-harmonic, which is what
    gives it the non-resolving shimmer (phi is the "most irrational" number, so
    the partials never lock into a repeating beat pattern)
  * the overall dynamic arc peaks at the golden section of the duration
  * the bell entries fall at recursive golden divisions of the timeline
  * the breath pulse is a 12s cycle split 1 : phi  (4.58s in / 7.42s out)

That last one is the only element with a physiological basis rather than an
aesthetic one: a slow breath with an exhale longer than the inhale is the
pattern that actually engages the parasympathetic response. The rest is
composition.
"""

import math
import os
import wave
import numpy as np

PHI = (1.0 + 5.0 ** 0.5) / 2.0
SR = 44100
DUR = 720.0                 # 12 minutes
PEAK_T = DUR / PHI          # 445.0 s — the golden section
ROOT = 110.0                # A2
CHUNK = 5.0
RMS_TARGET = -20.0        # matches the rest of the album

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(OUT_DIR, "_golden.f32")
WAV = os.path.join(OUT_DIR, "01-golden.wav")

rng = np.random.default_rng(1618)


# ---------------------------------------------------------------- envelopes

def arc(t):
    """Global dynamic shape: long rise to the golden section, longer settle."""
    up = 0.30 + 0.70 * (0.5 - 0.5 * np.cos(np.pi * np.clip(t / PEAK_T, 0, 1)))
    dn = 1.00 - 0.42 * (0.5 - 0.5 * np.cos(
        np.pi * np.clip((t - PEAK_T) / (DUR - PEAK_T), 0, 1)))
    e = np.where(t <= PEAK_T, up, dn)
    e *= np.clip(t / 45.0, 0, 1)                    # fade in
    e *= np.clip((DUR - t) / 75.0, 0, 1) ** 1.5     # fade out
    return e


def breath(t, depth=0.16):
    """12s cycle, inhale:exhale = 1:phi. Slow enough to breathe along with."""
    cycle = 12.0
    inh = cycle / (1.0 + PHI)
    ph = np.mod(t, cycle)
    up = 0.5 - 0.5 * np.cos(np.pi * ph / inh)
    dn = 0.5 + 0.5 * np.cos(np.pi * (ph - inh) / (cycle - inh))
    b = np.where(ph < inh, up, dn)
    return (1.0 - depth) + depth * b


def fade_in_at(t, start, length):
    return np.clip((t - start) / length, 0, 1)


# ---------------------------------------------------------------- voices

# Consonant core — keeps it warm and grounded. Slight detune per side.
CORE = [
    (ROOT / 2, 0.30, 0.00),          # 55  Hz  sub
    (ROOT,     0.26, 0.00),          # 110 Hz  root
    (ROOT * 1.5, 0.13, 60.0),        # 165 Hz  fifth
    (ROOT * 2, 0.10, 150.0),         # 220 Hz  octave
]

# phi-scaled partials — the shimmer. Staggered entries.
SHIMMER = [
    (ROOT * PHI ** 1, 0.062, 25.0),   # 178.0 Hz
    (ROOT * PHI ** 2, 0.050, 105.0),  # 288.0 Hz
    (ROOT * PHI ** 3, 0.036, 170.0),  # 466.0 Hz
    (ROOT * PHI ** 4, 0.024, 275.0),  # 753.9 Hz
    (ROOT * PHI ** 5, 0.014, 445.0),  # 1219.9 Hz
]

# Bell strikes at recursive golden divisions of the timeline, plus the
# Fibonacci seconds that land inside 12 minutes.
GOLDEN_TIMES = []
_t = DUR
while _t > 20:
    _t /= PHI
    GOLDEN_TIMES.append(_t)
FIB_TIMES = [t for t in (89, 144, 233, 377, 610) if t < DUR - 30]

BELLS = []
for i, bt in enumerate(sorted(GOLDEN_TIMES)):
    BELLS.append(dict(t=bt, f=ROOT * PHI ** (3 + (i % 3)),
                      amp=0.11, dec=11.0, pan=-0.55 if i % 2 else 0.55))
for i, bt in enumerate(FIB_TIMES):
    BELLS.append(dict(t=float(bt), f=ROOT * PHI ** (4 + (i % 3)),
                      amp=0.065, dec=8.0, pan=0.45 if i % 2 else -0.45))


def render_chunk(t):
    """t: float64 absolute-time array. Returns (left, right)."""
    n = t.size
    left = np.zeros(n)
    right = np.zeros(n)

    env = arc(t) * breath(t)

    # --- core drone --------------------------------------------------------
    # The detune pair lives INSIDE the signal (identical in both channels) so
    # the beating survives a mono sum. Width comes from amplitude panning only,
    # which cannot phase-cancel. The sub stays dead centre.
    for i, (f, amp, start) in enumerate(CORE):
        g = amp * fade_in_at(t, start, 50.0)
        g = g * (0.82 + 0.18 * np.sin(2 * np.pi * (f % 0.013 + 0.007) * t))
        # Unequal pair at a per-partial detune rate: the beat is a gentle ~5 dB
        # swell rather than a null, and the rates don't line up across partials.
        det = (0.043, 0.071, 0.109, 0.137)[i % 4]
        sig = 0.74 * (np.sin(2 * np.pi * f * t)
                      + 0.34 * np.sin(2 * np.pi * (f + det) * t + 0.9 + i))
        if f <= ROOT:                      # keep the low end mono and solid
            pan = np.zeros_like(t)
        else:
            pan = 0.40 * np.sin(2 * np.pi * (0.0083 / (PHI ** i)) * t + i * 1.3)
        left += g * sig * np.sqrt(0.5 * (1.0 - pan))
        right += g * sig * np.sqrt(0.5 * (1.0 + pan))

    # --- phi shimmer, slowly panning --------------------------------------
    for i, (f, amp, start) in enumerate(SHIMMER):
        lfo_r = 0.0131 / (PHI ** i)            # slow, never repeating together
        g = amp * fade_in_at(t, start, 90.0)
        g = g * (0.55 + 0.45 * np.sin(2 * np.pi * lfo_r * t + i * 1.7))
        pan = 0.62 * np.sin(2 * np.pi * (lfo_r * 0.41) * t + i * 2.3)
        sig = np.sin(2 * np.pi * f * t + i * 0.55)
        left += g * sig * np.sqrt(0.5 * (1.0 - pan))
        right += g * sig * np.sqrt(0.5 * (1.0 + pan))

    # --- bells -------------------------------------------------------------
    for b in BELLS:
        if t[-1] < b["t"] or t[0] > b["t"] + b["dec"] * 4:
            continue
        dt = t - b["t"]
        live = dt >= 0
        e = np.where(live, np.exp(-np.maximum(dt, 0) / b["dec"]), 0.0)
        e *= np.where(live, 1.0 - np.exp(-np.maximum(dt, 0) / 0.35), 0.0)  # soft attack
        tone = (np.sin(2 * np.pi * b["f"] * t)
                + 0.42 * np.sin(2 * np.pi * b["f"] * PHI * t + 0.4)
                + 0.18 * np.sin(2 * np.pi * b["f"] * PHI ** 2 * t + 1.1))
        sig = b["amp"] * e * tone
        left += sig * math.sqrt(0.5 * (1.0 - b["pan"]))
        right += sig * math.sqrt(0.5 * (1.0 + b["pan"]))

    left *= env
    right *= env
    return left, right


# ---------------------------------------------------------------- render

def main():
    total = int(DUR * SR)
    step = int(CHUNK * SR)
    kern = np.hanning(97)
    kern /= kern.sum()
    tail_l = np.zeros(len(kern) - 1)
    tail_r = np.zeros(len(kern) - 1)

    peak = 0.0
    sq_sum = 0.0
    sq_n = 0
    mid_lo, mid_hi = 0.20 * total, 0.80 * total
    with open(RAW, "wb") as raw:
        pos = 0
        while pos < total:
            m = min(step, total - pos)
            t = (np.arange(pos, pos + m, dtype=np.float64)) / SR
            l, r = render_chunk(t)

            # quiet filtered-noise "air" so it isn't sterile
            air_env = 0.020 * arc(t) * breath(t) * fade_in_at(t, 30.0, 120.0)
            for ch, tail in ((0, tail_l), (1, tail_r)):
                w = rng.standard_normal(m + len(kern) - 1)
                w[:len(kern) - 1] = tail
                filt = np.convolve(w, kern, mode="valid")
                tail[:] = w[-(len(kern) - 1):]
                if ch == 0:
                    l += filt * air_env
                else:
                    r += filt * air_env

            frame = np.empty(m * 2, dtype=np.float64)
            frame[0::2] = l
            frame[1::2] = r
            peak = max(peak, float(np.abs(frame).max()))
            if pos + m > mid_lo and pos < mid_hi:
                sq_sum += float((frame ** 2).sum())
                sq_n += frame.size
            raw.write(frame.astype(np.float32).tobytes())
            pos += m

    rms = math.sqrt(sq_sum / max(sq_n, 1))
    print(f"raw peak: {peak:.4f}  raw rms: {20 * math.log10(rms):.1f} dB")

    # Loudness-match the rest of the album (RMS of the middle 60%) with a peak
    # ceiling, rather than normalising to peak alone. Same mix, playlist level.
    gain = min((10 ** (RMS_TARGET / 20)) / rms, (10 ** (-1.0 / 20)) / peak)
    with open(RAW, "rb") as raw, wave.open(WAV, "wb") as wv:
        wv.setnchannels(2)
        wv.setsampwidth(2)
        wv.setframerate(SR)
        while True:
            buf = raw.read(step * 2 * 4)
            if not buf:
                break
            a = np.frombuffer(buf, dtype=np.float32).astype(np.float64) * gain
            a = np.tanh(a * 1.02) * 0.995          # gentle safety saturation
            wv.writeframes((a * 32767.0).astype("<i2").tobytes())

    os.remove(RAW)
    print(f"wrote {WAV}  ({os.path.getsize(WAV) / 1e6:.1f} MB)")
    print(f"golden section peak at {PEAK_T:.1f}s = {int(PEAK_T // 60)}:{int(PEAK_T % 60):02d}")
    print("bell times:", ", ".join(f"{b['t']:.0f}s" for b in sorted(BELLS, key=lambda x: x['t'])))


if __name__ == "__main__":
    main()
